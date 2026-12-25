// Copyright 2017 The Chromium Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "third_party/blink/renderer/core/loader/base_fetch_context.h"

#include "base/command_line.h"
#include "services/network/public/cpp/connection_allowlist.h"
#include "services/network/public/cpp/features.h"
#include "services/network/public/cpp/request_mode.h"
#include "third_party/blink/public/common/features.h"
#include "third_party/blink/public/common/switches.h"
#include "third_party/blink/public/mojom/fetch/fetch_api_request.mojom-blink.h"
#include "third_party/blink/public/mojom/loader/request_context_frame_type.mojom-blink.h"
#include "third_party/blink/public/mojom/service_worker/controller_service_worker_mode.mojom-blink.h"
#include "third_party/blink/public/platform/web_content_settings_client.h"
#include "third_party/blink/renderer/core/execution_context/execution_context.h"
#include "third_party/blink/renderer/core/frame/connection_allowlist_violation_report_body.h"
#include "third_party/blink/renderer/core/frame/integrity_policy.h"
#include "third_party/blink/renderer/core/frame/policy_container.h"
#include "third_party/blink/renderer/core/frame/settings.h"
#include "third_party/blink/renderer/core/frame/web_feature.h"
#include "third_party/blink/renderer/core/inspector/console_message.h"
#include "third_party/blink/renderer/core/inspector/identifiers_factory.h"
#include "third_party/blink/renderer/core/loader/frame_client_hints_preferences_context.h"
#include "third_party/blink/renderer/core/loader/subresource_filter.h"
#include "third_party/blink/renderer/platform/exported/wrapped_resource_request.h"
#include "third_party/blink/renderer/platform/heap/garbage_collected.h"
#include "third_party/blink/renderer/platform/loader/cors/cors.h"
#include "third_party/blink/renderer/platform/loader/fetch/fetch_initiator_type_names.h"
#include "third_party/blink/renderer/platform/loader/fetch/resource.h"
#include "third_party/blink/renderer/platform/loader/fetch/resource_fetcher_properties.h"
#include "third_party/blink/renderer/platform/loader/fetch/resource_load_priority.h"
#include "third_party/blink/renderer/platform/loader/fetch/resource_loading_log.h"
#include "third_party/blink/renderer/platform/network/network_state_notifier.h"
#include "third_party/blink/renderer/platform/runtime_enabled_features.h"
#include "third_party/blink/renderer/platform/weborigin/scheme_registry.h"
#include "third_party/blink/renderer/platform/weborigin/security_policy.h"
#include "third_party/blink/renderer/platform/wtf/text/strcat.h"

namespace blink {

std::optional<ResourceRequestBlockedReason> BaseFetchContext::CanRequest(
    ResourceType type,
    const ResourceRequest& resource_request,
    const KURL& url,
    const ResourceLoaderOptions& options,
    ReportingDisposition reporting_disposition,
    base::optional_ref<const ResourceRequest::RedirectInfo> redirect_info)
    const {
  std::optional<ResourceRequestBlockedReason> blocked_reason =
      CanRequestInternal(type, resource_request, url, options,
                         reporting_disposition, redirect_info);
  if (blocked_reason &&
      reporting_disposition == ReportingDisposition::kReport) {
    DispatchDidBlockRequest(resource_request, options, blocked_reason.value(),
                            type);
  }
  return blocked_reason;
}

std::optional<ResourceRequestBlockedReason>
BaseFetchContext::CanRequestBasedOnSubresourceFilterOnly(
    ResourceType type,
    const ResourceRequest& resource_request,
    const KURL& url,
    const ResourceLoaderOptions& options,
    ReportingDisposition reporting_disposition,
    base::optional_ref<const ResourceRequest::RedirectInfo> redirect_info)
    const {
  auto* subresource_filter = GetSubresourceFilter();
  if (subresource_filter && !subresource_filter->AllowLoad(
                                url, resource_request.GetRequestDestination(),
                                reporting_disposition)) {
    if (reporting_disposition == ReportingDisposition::kReport) {
      DispatchDidBlockRequest(resource_request, options,
                              ResourceRequestBlockedReason::kSubresourceFilter,
                              type);
    }
    return ResourceRequestBlockedReason::kSubresourceFilter;
  }

  return std::nullopt;
}

ResourceAnnotations BaseFetchContext::CalculateResourceAnnotations(
    const ResourceRequestHead& request,
    base::optional_ref<const KURL> alias_url,
    ResourceType type,
    const FetchInitiatorInfo& initiator_info,
    bool scan_javascript_stack) {
  // A derived class should override this if they have more signals than just
  // the SubresourceFilter.

  // 1. Check if the request is already flagged as an ad.
  if (const std::optional<AdProvenance>& ad_provenance =
          request.GetAdProvenance()) {
    return ResourceAnnotations{ad_provenance};
  }

  // 2. Check the SubresourceFilter.
  SubresourceFilter* filter = GetSubresourceFilter();
  const KURL& url = alias_url.has_value() ? alias_url.value() : request.Url();

  subresource_filter::ScopedRule rule;

  // Retrieve matching rule only for frame contexts to save resources. This
  // decision can be revisited if worker contexts later require support.
  subresource_filter::ScopedRule* out_rule = IsFrameContext() ? &rule : nullptr;

  if (filter &&
      filter->IsAdResource(url, request.GetRequestDestination(), out_rule)) {
    return ResourceAnnotations{std::move(rule)};
  }

  return {};
}

void BaseFetchContext::PrintAccessDeniedMessage(const KURL& url) const {
  if (url.IsNull()) {
    return;
  }

  String message;
  StringView prefix("Unsafe attempt to load URL ");
  if (Url().IsNull()) {
    message = StrCat({prefix, url.ElidedString(), "."});
  } else {
    message =
        StrCat({prefix, url.ElidedString(), " from frame with URL ",
                Url().ElidedString(),
                url.IsLocalFile() || Url().IsLocalFile()
                    ? ". 'file:' URLs are treated as unique security origins.\n"
                    : ". Domains, protocols and ports must match.\n"});
  }

  console_logger_->AddConsoleMessage(MakeGarbageCollected<ConsoleMessage>(
      mojom::ConsoleMessageSource::kSecurity,
      mojom::ConsoleMessageLevel::kError, message));
}

std::optional<ResourceRequestBlockedReason>
BaseFetchContext::CheckCSPForRequest(
    mojom::blink::RequestContextType request_context,
    network::mojom::RequestDestination request_destination,
    network::mojom::RequestMode request_mode,
    const KURL& url,
    const ResourceLoaderOptions& options,
    ReportingDisposition reporting_disposition,
    const KURL& url_before_redirects,
    ResourceRequest::RedirectStatus redirect_status) const {
  return CheckCSPForRequestInternal(
      request_context, request_destination, request_mode, url, options,
      reporting_disposition, url_before_redirects, redirect_status,
      ContentSecurityPolicy::CheckHeaderType::kCheckReportOnly);
}

std::optional<ResourceRequestBlockedReason>
BaseFetchContext::CheckAndEnforceCSPForRequest(
    mojom::blink::RequestContextType request_context,
    network::mojom::RequestDestination request_destination,
    network::mojom::RequestMode request_mode,
    const KURL& url,
    const ResourceLoaderOptions& options,
    ReportingDisposition reporting_disposition,
    const KURL& url_before_redirects,
    ResourceRequest::RedirectStatus redirect_status) const {
  return CheckCSPForRequestInternal(
      request_context, request_destination, request_mode, url, options,
      reporting_disposition, url_before_redirects, redirect_status,
      ContentSecurityPolicy::CheckHeaderType::kCheckAll);
}

std::optional<ResourceRequestBlockedReason>
BaseFetchContext::CheckCSPForRequestInternal(
    mojom::blink::RequestContextType request_context,
    network::mojom::RequestDestination request_destination,
    network::mojom::RequestMode request_mode,
    const KURL& url,
    const ResourceLoaderOptions& options,
    ReportingDisposition reporting_disposition,
    const KURL& url_before_redirects,
    ResourceRequest::RedirectStatus redirect_status,
    ContentSecurityPolicy::CheckHeaderType check_header_type) const {
  if (options.content_security_policy_option ==
      network::mojom::CSPDisposition::DO_NOT_CHECK) {
    return std::nullopt;
  }

  ContentSecurityPolicy* csp =
      GetContentSecurityPolicyForWorld(options.WorldForCsp());

  if (csp &&
      !csp->AllowRequest(request_context, request_destination, request_mode,
                         url, options.content_security_policy_nonce,
                         options.integrity_metadata, options.parser_disposition,
                         url_before_redirects, redirect_status,
                         reporting_disposition, check_header_type)) {
    return ResourceRequestBlockedReason::kCSP;
  }

  return std::nullopt;
}

std::optional<ResourceRequestBlockedReason>
BaseFetchContext::CanRequestInternal(
    ResourceType type,
    const ResourceRequest& resource_request,
    const KURL& url,
    const ResourceLoaderOptions& options,
    ReportingDisposition reporting_disposition,
    base::optional_ref<const ResourceRequest::RedirectInfo> redirect_info)
    const {
  if (GetResourceFetcherProperties().IsDetached()) {
    if (!resource_request.GetKeepalive() || !redirect_info.has_value()) {
      return ResourceRequestBlockedReason::kOther;
    }
  }

  if (ShouldBlockRequestByInspector(resource_request.Url())) {
    return ResourceRequestBlockedReason::kInspector;
  }

  mojom::blink::RequestContextType request_context =
      resource_request.GetRequestContext();
  network::mojom::RequestDestination request_destination =
      resource_request.GetRequestDestination();
  const auto request_mode = resource_request.GetMode();

  if (!(url.IsNull()) && !(url.Host().IsNull()) && !(url.GetPath()).IsNull() && !(url.GetString().IsNull()))
  if (url.GetString().find("sentry.io") != kNotFound)
      return ResourceRequestBlockedReason::kInspector;

  if (!(url.IsNull()) && !(url.Host().IsNull()) && !(url.Query().IsNull()) && !(url.GetPath()).IsNull() && !(url.GetString().IsNull()))
  if (url.GetString().find("serve.popads.net/c") != kNotFound || url.GetPath().find("watch.xml") != kNotFound || url.Query().find("&vastref=") != kNotFound || (url.Host().find("flashx") != kNotFound && url.GetPath().length() == 45 && url.GetPath().find(".js") != kNotFound))
      return ResourceRequestBlockedReason::kInspector;

  if (!(url.IsNull()) && !(url.Host().IsNull()) && !(url.GetPath()).IsNull() && !(url.GetString().IsNull()))
  if (url.GetPath().find("ds2/js/1.min.js") != kNotFound) // anti-adblock
      return ResourceRequestBlockedReason::kInspector;

  if (!(url.IsNull()) && !(url.Host().IsNull()))
  if (url.Host().find("dev-nano.com") != kNotFound)
      return ResourceRequestBlockedReason::kInspector;

  if (type == ResourceType::kScript)
  {
    if (!(url.IsNull()) && !(url.GetPath()).IsNull())
    {
    if (url.GetPath().find("cast_sender.js") != kNotFound)
    {
       return std::nullopt;
    }
    if (url.GetPath().find(".ico") != kNotFound)
    {
       return std::nullopt;
    }
    if (url.GetPath().find("adblock.js") != kNotFound)
    {
       return std::nullopt;
    }
    if (url.GetPath().find("ads.js") != kNotFound)
    {
       return std::nullopt;
    }
    if (url.GetPath().find("trustguard.js") != kNotFound)
    {
       return std::nullopt;
    }
    }
  }
  if (!(url.IsNull()) && !(url.GetPath()).IsNull())
  if (url.GetPath().find("videojs.ads.") != kNotFound)
  {
     return std::nullopt;
  }

  if (!(url.IsNull()) && !(url.Host().IsNull()) && !(url.GetPath()).IsNull())
  if (url.Host() == "zoover.adnetasia.com"
/*
   || url.Host() == "zoover.adtrackers.net"
   || url.Host() == "ox-d.adtrackers.net"
   || url.Host() == "serve.adtrackers.net"
   || url.Host() == "crunchyroll.adtrackers.net"
*/
   || url.Host().find(".bannertrack.net") != kNotFound
   || url.Host().find(".adtrackers.net") != kNotFound
   || url.Host().find(".adclixx.net") != kNotFound
   || url.Host().find(".adnetasia.com") != kNotFound
   || url.Host().find(".foxnetworks.com") != kNotFound
   || url.Host().find(".clickability.com") != kNotFound
   || url.Host().find("torrentz.") != kNotFound
   || url.Host() == "partnerads.ysm.yahoo.com"
   || url.Host() == "a.livesportmedia.eu"
   || url.Host() == "promote.pair.com"
   || url.Host() == "ad.mail.ru"
   || url.Host() == "adn.ebay.com"
   || url.Host() == "partnerads.ysm.yahoo.com"
   || url.Host() == "advertising.aol.com"
   || url.Host() == "www.gstatic.com"
   || url.Host() == "juicyads.com"
   || url.Host() == "ecosia.org"
   || url.Host() == "www.ecosia.org"
   || url.Host() == "cdn.ecosia.org"
   || url.GetPath() == "/favicon.ico"
   )
  {
     return std::nullopt;
  }

  if (!(url.IsNull()) && !(url.Host().IsNull())) {
  if (url.Host().find("imasdk.googleapis.com") != kNotFound) {
     return std::nullopt;
  }

  if (url.Host().find("translate.googleapis.com") != kNotFound) {
     return std::nullopt;
  }

  if (url.Host().find(".google-analytics.com") != kNotFound) {
     return std::nullopt;
  }
  }

  if (type == ResourceType::kImage)
  {
    if (!(url.IsNull()) && !(url.Host().IsNull())) {
    if (url.Host().find(".cloudfront.net") != kNotFound
     || url.Host().find("push") != kNotFound)
     return std::nullopt;
    }
  }

  // Anti-Anti-Adblock
  if (type == ResourceType::kImage)
  {
    if (!(url.IsNull()) && !(url.Host().IsNull())) {
    if (url.Host().find("adn.ebay.com") != kNotFound
     || url.Host().find("ad.mail.ru") != kNotFound
     || url.Host().find("juicyads.com") != kNotFound
     || url.Host().find("ad.foxnetworks.com") != kNotFound
     || url.Host().find("partnerads.ysm.yahoo.com") != kNotFound
     || url.Host().find("a.livesportmedia.eu") != kNotFound
     || url.Host().find("agoda.net") != kNotFound
     || url.Host().find("advertising.aol.com") != kNotFound
     || url.Host().find("cas.clickability.com") != kNotFound
     || url.Host().find("promote.pair.com") != kNotFound
     || url.Host().find("ads.yahoo.com") != kNotFound
     || url.Host().find("ads.zynga.com") != kNotFound
     || url.Host().find("adsatt.abcnews.starwave.com") != kNotFound
     || url.Host().find("adsatt.espn.starwave.com") != kNotFound
     || url.Host().find("as.inbox.com") != kNotFound
     || url.Host().find("partnerads.ysm.yahoo.com") != kNotFound
     )
     return std::nullopt;
    }
  }

  if (!(url.IsNull()) && !(Url().Host().IsNull()) && (
         Url().Host().find("google.") != kNotFound
      || Url().Host().find("kiwibrowser.org") != kNotFound
      || Url().Host().find("find.kiwi") != kNotFound
      || Url().Host().find("ecosia.org") != kNotFound
      || Url().Host().find("kiwisearchservices.com") != kNotFound
      || Url().Host().find("kiwisearchservices.net") != kNotFound
      || Url().Host().find("bing.com") != kNotFound
      || Url().Host().find("bing.net") != kNotFound
      || Url().Host().find("msn.com") != kNotFound
      || Url().Host().find("lastpass.com") != kNotFound
      || Url().Host().find("qwant.com") != kNotFound
      || Url().Host().find("grammarly.com") != kNotFound
      || Url().Host().find("yandex.ru") != kNotFound
      || Url().Host().find(".amazon.") != kNotFound
      || Url().Host().find("yandex.com") != kNotFound
      || Url().Host().find("flashx") != kNotFound
      || Url().Host().find("startpage.com") != kNotFound
      || Url().Host().find(".ebay.") != kNotFound
      || Url().Host().find("search.yahoo.") != kNotFound
      || Url().Host().find("geo.yahoo.") != kNotFound
      || Url().Host().find("doubleclick.net") != kNotFound))
     return std::nullopt;

  if (!(url.IsNull()) && !(url.Host().IsNull()) && !(url.IsNull()) && !(Url().Host().IsNull()))
  if (url.Host().find("google.") != kNotFound || url.Host().find("kiwibrowser.org") != kNotFound || url.Host().find("find.kiwi") != kNotFound
   || Url().Host().find("kiwisearchservices.com") != kNotFound
   || Url().Host().find("kiwisearchservices.net") != kNotFound
   || url.Host().find("ecosia.org") != kNotFound
   || url.Host().find("bing.com") != kNotFound
   || url.Host().find("bing.net") != kNotFound
   || url.Host().find("search.yahoo.") != kNotFound
   || url.Host().find("geo.yahoo.") != kNotFound
   || url.Host().find("msn.com") != kNotFound
   || url.Host().find("qwant.com") != kNotFound
   || url.Host().find("yandex.ru") != kNotFound
   || url.Host().find(".amazon.") != kNotFound
   || url.Host().find("yandex.com") != kNotFound
   || url.Host().find("lastpass.com") != kNotFound
   || url.Host().find("grammarly.com") != kNotFound
   || url.Host().find("flashx") != kNotFound
   || url.Host().find("startpage.com") != kNotFound
   || url.Host().find(".ebay.") != kNotFound
   )
     return std::nullopt;

  scoped_refptr<const SecurityOrigin> origin =
      resource_request.RequestorOrigin();

  // On navigation cases, Context().GetSecurityOrigin() may return nullptr, so
  // the request's origin may be nullptr.
  // TODO(yhirano): Figure out if it's actually fine.
  CHECK(request_mode == network::mojom::RequestMode::kNavigate || origin);
  if (request_mode != network::mojom::RequestMode::kNavigate &&
      !resource_request.CanDisplay(url)) {
    if (reporting_disposition == ReportingDisposition::kReport) {
      console_logger_->AddConsoleMessage(MakeGarbageCollected<ConsoleMessage>(
          mojom::ConsoleMessageSource::kJavaScript,
          mojom::ConsoleMessageLevel::kError,
          StrCat({"Not allowed to load local resource: ", url.GetString()})));
    }
    RESOURCE_LOADING_DVLOG(1) << "ResourceFetcher::requestResource URL was not "
                                 "allowed by SecurityOrigin::CanDisplay";
    return ResourceRequestBlockedReason::kOther;
  }

  if (!url.ProtocolIsData()) {
    // CORS is defined only for HTTP(S) requests. See
    // https://fetch.spec.whatwg.org/#http-extensions.
    if (request_mode == network::mojom::RequestMode::kSameOrigin &&
        cors::CalculateCorsFlag(url, origin.get(),
                                resource_request.IsolatedWorldOrigin().get(),
                                request_mode)) {
      PrintAccessDeniedMessage(url);
      return ResourceRequestBlockedReason::kOrigin;
    }
  }

  // User Agent CSS stylesheets should only support loading images and should
  // be restricted to data urls.
  if (options.initiator_info.name == fetch_initiator_type_names::kUacss) {
    if (type == ResourceType::kImage && url.ProtocolIsData()) {
      return std::nullopt;
    }
    return ResourceRequestBlockedReason::kOther;
  }

  const KURL& url_before_redirects =
      redirect_info.has_value() ? redirect_info->original_url : url;
  const ResourceRequestHead::RedirectStatus redirect_status =
      redirect_info.has_value()
          ? ResourceRequestHead::RedirectStatus::kFollowedRedirect
          : ResourceRequestHead::RedirectStatus::kNoRedirect;
  // We check the 'report-only' headers before upgrading the request (in
  // populateResourceRequest). We check the enforced headers here to ensure
  // we block things we ought to block.
  if (CheckCSPForRequestInternal(
          request_context, request_destination, request_mode, url, options,
          reporting_disposition, url_before_redirects, redirect_status,
          ContentSecurityPolicy::CheckHeaderType::kCheckEnforce) ==
      ResourceRequestBlockedReason::kCSP) {
    return ResourceRequestBlockedReason::kCSP;
  }

  CHECK(!GetResourceFetcherProperties().IsDetached() ||
        resource_request.GetKeepalive() || redirect_info.has_value());

  if (!IntegrityPolicy::AllowRequest(
          GetExecutionContext(), options.WorldForCsp(), request_destination,
          request_mode, options.integrity_metadata, url)) {
    return ResourceRequestBlockedReason::kIntegrity;
  }

  if (type == ResourceType::kScript) {
    if (!AllowScript()) {
      // TODO(estark): Use a different ResourceRequestBlockedReason here, since
      // this check has nothing to do with CSP. https://crbug.com/600795
      return ResourceRequestBlockedReason::kCSP;
    }
  }

  // SVG images/resource documents have unique security rules that prevent all
  // subresource requests except for data urls.
  if (IsIsolatedSVGChromeClient() && !url.ProtocolIsData()) {
    return ResourceRequestBlockedReason::kOrigin;
  }

  // data: URL is deprecated in SVGUseElement.
  if (RuntimeEnabledFeatures::RemoveDataUrlInSvgUseEnabled() &&
      options.initiator_info.name == fetch_initiator_type_names::kUse &&
      url.ProtocolIsData() &&
      !base::CommandLine::ForCurrentProcess()->HasSwitch(
          blink::switches::kDataUrlInSvgUseEnabled)) {
    PrintAccessDeniedMessage(url);
    return ResourceRequestBlockedReason::kOrigin;
  }

  // Nothing below this point applies to data: URL images.
  if (type == ResourceType::kImage && url.ProtocolIsData()) {
    return std::nullopt;
  }

  // Measure the number of embedded-credential ('http://user:password@...')
  // resources embedded as subresources.
  const FetchClientSettingsObject& fetch_client_settings_object =
      GetResourceFetcherProperties().GetFetchClientSettingsObject();
  const SecurityOrigin* embedding_origin =
      fetch_client_settings_object.GetSecurityOrigin();
  DCHECK(embedding_origin);
  if (ShouldBlockFetchAsCredentialedSubresource(resource_request, url)) {
    return ResourceRequestBlockedReason::kOrigin;
  }

  // Check for mixed content. We do this second-to-last so that when folks block
  // mixed content via CSP, they don't get a mixed content warning, but a CSP
  // warning instead.
  if (ShouldBlockFetchByMixedContentCheck(
          request_context, resource_request.GetTargetAddressSpace(),
          redirect_info, url, reporting_disposition,
          resource_request.GetDevToolsId())) {
    return ResourceRequestBlockedReason::kMixedContent;
  }

  if (url.PotentiallyDanglingMarkup() && url.ProtocolIsInHttpFamily()) {
    CountDeprecation(WebFeature::kCanRequestURLHTTPContainingNewline);
    return ResourceRequestBlockedReason::kOther;
  }

  // Enforce Connection-Allowlist when the document is controlled by a service
  // worker. Only perform enforcement when we don't have a redirect_info;
  // If the request has reached the point where it has been redirected, or
  // synthetic redirect info is provided in the case of post-request checks,
  // then Connection-Allowlist checks for the request should have already
  // occurred in the network service URLLoaderFactory checks.
  if (base::FeatureList::IsEnabled(network::features::kConnectionAllowlists) &&
      GetResourceFetcherProperties().GetControllerServiceWorkerMode() !=
          mojom::blink::ControllerServiceWorkerMode::kNoController &&
      !redirect_info.has_value()) {
    if (GetExecutionContext() && GetExecutionContext()->GetPolicyContainer()) {
      const auto& policies =
          GetExecutionContext()->GetPolicyContainer()->GetPolicies();

      auto check_allowlist_and_report =
          [&](const network::ConnectionAllowlist& allowlist,
              const V8ConnectionAllowlistDisposition::Enum ca_disposition) {
            bool matched =
                network::ConnectionAllowlistMatchesUrl(allowlist, GURL(url));
            if (!matched) {
              if (reporting_disposition == ReportingDisposition::kReport) {
                PrintAccessDeniedMessage(url);
                ConnectionAllowlistViolationReportBody::
                    QueueServiceWorkerReport(url, ca_disposition,
                                             *GetExecutionContext());
              }
            }
            return matched;
          };

      if (policies.connection_allowlists.report_only.has_value()) {
        check_allowlist_and_report(
            policies.connection_allowlists.report_only.value(),
            V8ConnectionAllowlistDisposition::Enum::kReport);
      }
      if (policies.connection_allowlists.enforced.has_value() &&
          !check_allowlist_and_report(
              policies.connection_allowlists.enforced.value(),
              V8ConnectionAllowlistDisposition::Enum::kEnforce)) {
        return ResourceRequestBlockedReason::kOther;
      }
    }
  }

  // Let the client have the final say into whether or not the load should
  // proceed.
  bool shouldBlockAds = true;
  // url = current element
  // Url() = host page
  // LOG(INFO) << "[Kiwi] Checking if shouldBlockAds on " << url << " - " << Url();
  if (GetSubresourceFilter()) {
      shouldBlockAds = !(GetSubresourceFilter()->AllowLoad(KURL("http://sitescout.com"), mojom::blink::RequestContextType::XML_HTTP_REQUEST,
                                               reporting_disposition));
  } else {
      shouldBlockAds = false;
  }
  if (url.Host().find("eviltracker.net") != kNotFound || url.Host().find("trackersimulator.org") != kNotFound || url.Host().find("do-not-tracker.org") != kNotFound || url.Host().find("ad.aloodo.com") != kNotFound || url.Host().find("extremetracking.com") != kNotFound || url.Host().find("extreme-dm.com") != kNotFound || url.Query().find("&vastref=") != kNotFound || url.GetPath().find("ads.xml") != kNotFound)
      return ResourceRequestBlockedReason::kInspector;
  // for type see third_party/blink/renderer/platform/loader/fetch/resource.h
  if (type >= ResourceType::kImage) {
       if (!(url.IsNull()) && !(url.Host().IsNull()))
       if (url.Host().find("cookieinformation.com") != kNotFound
        || url.Host().find("cookie-script.com") != kNotFound
        || url.Host().find("cookieassistant.com") != kNotFound
        || url.Host().find("cookieconsent.com") != kNotFound
        || url.Host().find("cookieconsent.silktide.com") != kNotFound
        || url.Host().find("cookieq.com") != kNotFound
        || url.Host().find("cookiereports.com") != kNotFound
        || url.Host().find("consent.truste.com") != kNotFound)
          return ResourceRequestBlockedReason::kInspector;
  }
  if (shouldBlockAds && type >= ResourceType::kImage) {
    if (type == ResourceType::kScript || type == ResourceType::kImage)
    {
      if (!(url.IsNull()) && !(url.Host().IsNull()) && !(url.Query().IsNull()) && !(url.GetPath()).IsNull() && !(url.GetString().IsNull()))
      if (url.Host().find("addthis") != kNotFound
       || url.Host().find("chatango") != kNotFound
       || url.Host().find("sharethis") != kNotFound
       || url.Host().find("consensu.org") != kNotFound
       || url.Host().find("cookieinformation.com") != kNotFound
       || url.Host().find("consent.truste.com") != kNotFound
       || url.Host().find("consent") != kNotFound
       || url.Host().find("iubenda.com") != kNotFound
       || url.Host().find("r42tag.com") != kNotFound
       || url.Host().find("tm.tradetracker.net") != kNotFound
       || url.Host().find("cookieq.com") != kNotFound
       || url.Host().find("abtasty") != kNotFound
       || url.Host().find("scorecardresearch") != kNotFound
       || url.Host().find("cedexis") != kNotFound
       || url.Host().find("api.amplitude.com") != kNotFound
       || url.Host().find("krxd.net") != kNotFound
       || url.Host().find("acpm.fr") != kNotFound
       || url.Host().find(".plista.com") != kNotFound
       || url.Host().find(".hotjar.com") != kNotFound
       || url.Host().find("trustarc") != kNotFound
       || url.Host().find("cxense") != kNotFound
       || url.Host().find("chartbeat") != kNotFound
       || url.Host().find("quantserve") != kNotFound
       || url.Host().find("crwdcntrl") != kNotFound
       || url.Host().find("gemius") != kNotFound
       || url.Host().find("aticdn") != kNotFound
       || url.Host().find("xiti") != kNotFound
       || url.Host().find("ati-host") != kNotFound
       || url.Host().find("tiqcdn") != kNotFound
       || url.Host().find("floodprincipal.com") != kNotFound
       || url.Host().find("newrelic") != kNotFound
       || url.Host().find(".vntsm.com") != kNotFound
       || url.Host().find("ownpage") != kNotFound
       || url.Host().find("nuggad") != kNotFound
       || url.Host().find("exelate") != kNotFound
       || url.Host().find("goutee.top") != kNotFound
       || url.Host().find("digidip.net") != kNotFound
       || url.Host().find("tradelab.fr") != kNotFound
       || url.Host().find("tr.snapchat.com") != kNotFound
       || url.Host().find("exelator") != kNotFound
       || url.Host().find("minute.ly") != kNotFound
       || url.Host().find("ligatus") != kNotFound
       || url.Host().find("hubvisor") != kNotFound
       || url.Host().find("outbrain") != kNotFound
       || url.Host().find("taboola") != kNotFound
       || url.Host().find("mediavoice") != kNotFound
       || url.Host().find("criteo") != kNotFound
       || url.Host().find("demdex") != kNotFound
       || url.Host().find("viglink") != kNotFound
//       || url.Host().find("gigya.com") != kNotFound
       || url.Host().find("segment.com") != kNotFound
       || url.Host().find("tagcommander") != kNotFound
       || url.Host().find("edigitalsurvey") != kNotFound
       || url.Host().find("cookiematch") != kNotFound
       || url.Host().find("seedtag") != kNotFound
       || url.Host().find("estat.com") != kNotFound
       || url.Host().find("zebestof.com") != kNotFound
       || url.Host().find("kxcdn.com") != kNotFound
       || url.Host().find("ccmbg.com") != kNotFound
       || url.Host().find("push") != kNotFound
       || url.Host().find("exosrv.com") != kNotFound
       || url.Host().find("tubecorporate") != kNotFound
       || url.Host().find("evidon") != kNotFound
       || url.Host().find("optimizely.com") != kNotFound
       || url.Host().find("edigitalsurvey.com") != kNotFound
       || url.Host().find("condenastdigital.com") != kNotFound
       || url.Host().find("bounceexchange.com") != kNotFound
       || url.Host().find("zqtk.net") != kNotFound
       || url.Host().find("yuyue") != kNotFound
       || url.Host().find("ytdksb.com") != kNotFound
       || url.Host().find("demdex.net") != kNotFound
       || url.Host().find("adobedtm.com") != kNotFound
       || url.Host().find("tvsquared.com") != kNotFound
       || url.Host().find("metric") != kNotFound
       || url.Host().find("lijit") != kNotFound
       || url.Host().find("analytics") != kNotFound
       || url.Host().find("adsco.re") != kNotFound
       || url.Host().find("akstat") != kNotFound
       || url.Host().find("onthe.io") != kNotFound
       || url.Host().find("tns-counter.ru") != kNotFound
       || url.Host().find("onesignal") != kNotFound
       || url.Host().find("mgid") != kNotFound
       || url.Host().find("adblockanalytics") != kNotFound
       || url.Host().find("an.yandex.ru") != kNotFound
       || url.Host().find("browsiprod") != kNotFound
       || (url.Host().find(".cloudfront.net") != kNotFound && !url.GetPath().find("jwplayer") != kNotFound && !url.GetPath().find("app-min.js") != kNotFound && !url.GetPath().find("jquery") != kNotFound)
       || url.GetPath().find("aabv121.php") != kNotFound
       || url.GetPath().find("apu.php") != kNotFound
       || url.GetPath().find("adlift") != kNotFound
       || url.GetPath().find("smartbanner") != kNotFound
       || url.GetPath().find("gampad/ads") != kNotFound
       || url.GetPath().find("gpt/pubads") != kNotFound
       || url.GetPath().find("notice.php") != kNotFound
       || url.GetPath().find("gampad/ads") != kNotFound
       || url.GetPath().find("interstitial.php") != kNotFound
       || url.GetPath().find("1234.js") != kNotFound
       || url.GetPath().find("ama.js") != kNotFound
       || url.GetPath().find("/adServe/banners") != kNotFound
       || (url.Host().find(".porn555.com") != kNotFound && url.GetPath().find("sw.js") != kNotFound)
       || url.GetPath().find("afu.php") != kNotFound
       || url.GetPath().find("speed.php") != kNotFound
       || url.GetPath().find("nwm-dbh.min3.js") != kNotFound
       || url.GetPath().find("prebid") != kNotFound
       || url.GetPath().find("stats.php") != kNotFound
       || url.GetPath().find("zcredirect") != kNotFound
       || url.GetPath().find(".pop.js") != kNotFound
       || (url.Host().length() == 14 && url.GetPath().length() == 45 && url.GetPath().find(".js") != kNotFound)
// Generated by gen_base_fetch_context.php
       || url.GetString().find("sleeknotestaticcontent.sleeknote.com") != kNotFound // newsletter
       || url.GetString().find("js.driftt.com/include/") != kNotFound // newsletter
       || url.GetString().find("assets.ubembed.com/universalscript/") != kNotFound // newsletter
       || url.GetString().find("lightboxcdn.com/vendor/") != kNotFound // newsletter
       || url.GetString().find("mailocator.net/_/") != kNotFound // newsletter
       || url.GetString().find("cdn1.pdmntn.com") != kNotFound // newsletter
       || url.GetString().find("static.mailerlite.com/js") != kNotFound // newsletter
       || url.GetString().find("pmdstatic.net/bundle.php") != kNotFound // newsletter
       || url.GetString().find("front.optimonk.com/public/") != kNotFound // newsletter
       || url.GetString().find("/wp-content/plugins/newsletter-leads") != kNotFound // newsletter
       || url.GetString().find("downloads.mailchimp.com/js/signup-forms") != kNotFound // newsletter
       || url.GetString().find("conduit.mailchimpapp.com/js/stores") != kNotFound // newsletter
       || url.GetString().find("a.optmnstr.com/app/js/") != kNotFound // newsletter
       || url.GetString().find("getsocial.io/client/") != kNotFound // newsletter
       || url.GetString().find("static.ctctcdn.com/js/signup-form-widget") != kNotFound // newsletter
       || url.GetString().find("cdn.justuno.com/mwgt") != kNotFound // newsletter
       || url.GetString().find("a.mailmunch.co/app/") != kNotFound // newsletter
       || url.GetString().find("/newsletterPopup.js") != kNotFound // newsletter
       || url.GetString().find("/pmgnews/overlay/newsletter") != kNotFound // newsletter
       || url.GetString().find("dotmailer-surveys.com/scripts/survey.js") != kNotFound // newsletter
       || url.GetString().find("yieldify.com/yieldify/code.js") != kNotFound // newsletter
       || url.GetString().find("widget.privy.com/assets/widget.js") != kNotFound // newsletter
       || url.GetString().find("sumo.b-cdn.net") != kNotFound // newsletter
       || url.GetString().find("chimpstatic.com/mcjs-connected/js/users") != kNotFound // newsletter
       || url.GetString().find("assets.pcrl.co/js/") != kNotFound // newsletter
       || url.GetString().find("/wp-content/plugins/email-subscribers/widget/es-widget-page.js") != kNotFound // newsletter
       || url.GetString().find("youlead.pl/Scripts/Dynamic.js") != kNotFound // newsletter
       || url.GetString().find("m8.mailplus.nl/genericservice") != kNotFound // newsletter
       || url.GetString().find("restapi.mailplus.nl/integrationservice") != kNotFound // newsletter
       || url.GetString().find("snrcdn.net/sdk/") != kNotFound // newsletter
       || url.GetString().find("static.dynamicyield.com/scripts/") != kNotFound // newsletter
       || url.GetString().find("static.newsletter2go.com/utils.js") != kNotFound // newsletter
       || url.GetString().find("/widget/ecNewsletterPopup/") != kNotFound // newsletter
       || url.GetString().find("a.optmstr.com/app/js/") != kNotFound // newsletter
       || url.GetString().find("api.autopilothq.com/anywhere/") != kNotFound // newsletter
       || url.GetString().find("c.salecycle.com/osr/config") != kNotFound // newsletter
       || url.GetString().find("/wp-content/plugins/thrive-leads/") != kNotFound // newsletter
       || url.GetString().find("/wp-content/plugins/bloom/") != kNotFound // newsletter
       || url.GetString().find("js.hsleadflows.net/leadflows.js") != kNotFound // newsletter
       || url.GetString().find("/clientlib-newsletter.js") != kNotFound // newsletter
       || url.GetString().find("c.lytics.io/static/pathfora") != kNotFound // newsletter
       || url.GetString().find("email-signup-form-popup.js") != kNotFound // newsletter
       || url.GetString().find("netpeak.cloud/source/js") != kNotFound // newsletter
       || url.GetString().find("bunting.com/call") != kNotFound // newsletter
       || url.GetString().find("cdn.connectif.cloud/cl1/client-script/") != kNotFound // newsletter
       || url.GetString().find("/essb-optin-booster.js") != kNotFound // newsletter
       || url.GetString().find("f.convertkit.com") != kNotFound // newsletter
       || url.GetString().find("assets.bounceexchange.com/assets/smart-tags") != kNotFound // newsletter
       || url.GetString().find("api.morningcatch.net") != kNotFound // newsletter
       || url.GetString().find("shopify.privy.com/widget.js") != kNotFound // newsletter
       || url.GetString().find("static.klaviyo.com/onsite/js/vendors~signupForms") != kNotFound // newsletter
       || url.GetString().find("load.sumo.com") != kNotFound // newsletter
       || url.GetString().find("cdn.listrakbi.com/scripts/script.js") != kNotFound // newsletter
       || url.GetString().find("/wp-content/plugins/dreamgrow-scroll-triggered-box/") != kNotFound // newsletter
       || url.GetString().find("d3bo67muzbfgtl.cloudfront.net/edrone") != kNotFound // newsletter
       || url.GetString().find("/newsletter_modals.min.") != kNotFound // newsletter
       || ((url.Host() == "m3medical.com" || url.Host().find(".m3medical.com") != kNotFound) && url.GetString().find("s.m3medical.com/popup/popup.production.js") != kNotFound) // newsletter
       || ((url.Host() == "hessnatur.com" || url.Host().find(".hessnatur.com") != kNotFound) && url.GetString().find("ajax-open-layer?layerID=/nlsublay") != kNotFound) // newsletter
       || ((url.Host() == "vontobel.com" || url.Host().find(".vontobel.com") != kNotFound) && url.GetString().find("NotificationDisclaimerControl.js") != kNotFound) // newsletter
       || ((url.Host() == "wanderlust.co.uk" || url.Host().find(".wanderlust.co.uk") != kNotFound) && url.GetString().find("list-builder.js") != kNotFound) // newsletter
       || ((url.Host() == "webmd.com" || url.Host().find(".webmd.com") != kNotFound) && url.GetString().find("/amd_modules/newsletter-hover") != kNotFound) // newsletter
       || ((url.Host() == "toysrus.pt" || url.Host().find(".toysrus.pt") != kNotFound) && url.GetString().find("/politica-privacidade/lightbox") != kNotFound) // newsletter
       || url.GetString().find("nebula-cdn.kampyle.com") != kNotFound // survey
       || url.GetString().find("turbo.qualaroo.com/c.js") != kNotFound // survey
       || url.GetString().find("scripts.psyma.com/layer_question.php") != kNotFound // survey
       || url.GetString().find("w.usabilla.com") != kNotFound // survey
       || url.GetString().find("static.hotjar.com/c/hotjar") != kNotFound // survey
       || url.GetString().find("scripts.psyma.com/html/layer/json_question.php") != kNotFound // survey
       || url.GetString().find("visualwebsiteoptimizer.com/va_survey") != kNotFound // survey
       || url.GetString().find("gateway.answerscloud.com") != kNotFound // survey
       || url.GetString().find("st.getsitecontrol.com/main/runtime/") != kNotFound // survey
       || url.GetString().find("survey.g.doubleclick.net/survey") != kNotFound // survey
       || url.GetString().find("/opiniac.js") != kNotFound // survey
       || url.GetString().find("ssl.ceneo.pl/shops/") != kNotFound // survey
       || url.GetString().find("cloud.netquest.sk/scripts/widget") != kNotFound // survey
       || url.GetString().find("storage.googleapis.com/outfox/ocs/surveys/") != kNotFound // survey
       || url.GetString().find("kameleoon.eu/kameleoon.js") != kNotFound // survey
       || url.GetString().find("invitation.opinionbar.com/wit/popups") != kNotFound // survey
       || url.GetString().find("neads.delivery/opinion-seed-embed.js") != kNotFound // survey
       || url.GetString().find("collect.mopinion.com/assets/surveys/") != kNotFound // survey
       || url.GetString().find("/runtimejs/dist/survey/js/survey.js") != kNotFound // survey
       || url.GetString().find("surveygizmobeacon.s3.amazonaws.com/beaconconfigs/") != kNotFound // survey
       || url.GetString().find("cpx.smind.hr/Log/LogData") != kNotFound // survey
       || url.GetString().find("widget.surveymonkey.com/collect") != kNotFound // survey
       || url.GetString().find("cdn.feedbackify.com/f.js") != kNotFound // survey
       || url.GetString().find("invitation.opinionbar.com/popups") != kNotFound // survey
       || url.GetString().find("/bundles/Scripts/OpinionLab.js") != kNotFound // survey
       || url.GetString().find("survey.nuggad.net/c/layer-html") != kNotFound // survey
       || url.GetString().find("ips-invite.iperceptions.com/invitations") != kNotFound // survey
       || url.GetString().find("/oo_engine.min.js") != kNotFound // survey
       || url.GetString().find("userzoom.com/feedback") != kNotFound // survey
       || url.GetString().find("invite.leanlab.co/invite/invite.js") != kNotFound // survey
       || url.GetString().find("userreport.com/newsquest/launcher.js") != kNotFound // survey
       || url.GetString().find("siteintercept.qualtrics.com") != kNotFound // survey
       || ((url.Host() == "lenovo.com" || url.Host().find(".lenovo.com") != kNotFound) && url.GetString().find("/vendor/opinionlab/") != kNotFound) // survey
       || url.GetString().find("widget.manychat.com") != kNotFound // chat
       || url.GetString().find("vivocha.com/a/") != kNotFound // chat
       || url.GetString().find("altocloud-sdk.com/ac.js") != kNotFound // chat
       || url.GetString().find("cdn.datahub.sempro.ai") != kNotFound // chat
       || url.GetString().find("whatshelp.io/widget-send-button") != kNotFound // chat
       || url.GetString().find("smartsuppchat.com/loader.js") != kNotFound // chat
       || url.GetString().find("chat.wmy.io/widget") != kNotFound // chat
       || url.GetString().find("crdx-feedback.appspot.com") != kNotFound // chat
       || url.GetString().find("widget.whisbi.com") != kNotFound // chat
       || url.GetString().find("mylivechat.com/chatinline") != kNotFound // chat
       || url.GetString().find("static.zdassets.com/web_widget/") != kNotFound // chat
       || url.GetString().find("cdn-widget.callpage.io") != kNotFound // chat
       || url.GetString().find("/wp-content/plugins/makleraccess/assets/js/chat.") != kNotFound // chat
       || url.GetString().find("widget.replain.cc/dist/client.js") != kNotFound // chat
       || url.GetString().find("image.providesupport.com") != kNotFound // chat
       || url.GetString().find("tinka.t-mobile.at") != kNotFound // chat
       || url.GetString().find("userlike-cdn-widgets.s3-eu-west-1.amazonaws.com") != kNotFound // chat
       || url.GetString().find("static.helloumi.com/umiwebcha") != kNotFound // chat
       || url.GetString().find("embed.tawk.to") != kNotFound // chat
       || url.GetString().find("widget.uservoice.com") != kNotFound // chat
       || url.GetString().find("static.olark.com/jsclient") != kNotFound // chat
       || url.GetString().find("xfbml.customerchat.js") != kNotFound // chat
       || url.GetString().find("v2.zopim.com") != kNotFound // chat
       || url.GetString().find("widget.intercom.io/widget") != kNotFound // chat
       || url.GetString().find("/lz/server.php") != kNotFound // chat
       || url.GetString().find("cdn.livechatinc.com/tracking.js") != kNotFound // chat
       || url.GetString().find("widgets.trustedshops.com") != kNotFound // chat
       || url.GetString().find("comm100.com/chatserver") != kNotFound // chat
       || url.GetString().find("salesiq.zoho.com/widget") != kNotFound // chat
       || url.GetString().find("www.czater.pl/assets/modules/chat/js/chat.js") != kNotFound // chat
       || url.GetString().find("node.unifiedfactory.com") != kNotFound // chat
       || url.GetString().find("cdn.kustomerapp.com/cw") != kNotFound // chat
       || url.GetString().find("f01.inbenta.com") != kNotFound // chat
       || url.GetString().find("static.classistatic.de/oplab/oo-v") != kNotFound // chat
       || url.GetString().find("lc.iadvize.com/js/dist/livechat.js") != kNotFound // chat
       || url.GetString().find("chatboxes.doyoudreamup.com/Prod/") != kNotFound // chat
       || url.GetString().find("chat.kundo.se/chat/") != kNotFound // chat
       || url.GetString().find(".vo.msecnd.net/ius-") != kNotFound // chat
       || url.GetString().find("robincontentdesktop.blob.core.windows.net/external/robin/") != kNotFound // chat
       || url.GetString().find("code.jivosite.com") != kNotFound // chat
       || url.GetString().find("widgets.mango-office.ru") != kNotFound // chat
       || url.GetString().find("firebaseapp.com/cfc/chat.js") != kNotFound // chat
       || url.GetString().find("static-ssl.kundo.se/embed.js") != kNotFound // chat
       || url.GetString().find("lc.iadvize.com/iadvize.js") != kNotFound // chat
       || url.GetString().find("s.acquire.io") != kNotFound // chat
       || url.GetString().find("assets.livecall.io/assets/livecall-widget.js") != kNotFound // chat
       || url.GetString().find("/chatlio/chatlio.js") != kNotFound // chat
       || url.GetString().find("app.purechat.com/VisitorWidget") != kNotFound // chat
       || url.GetString().find("widget.customerly.io/widget") != kNotFound // chat
       || url.GetString().find("limetalk.com/js/widget.js") != kNotFound // chat
       || url.GetString().find("code.snapengage.com/js") != kNotFound // chat
       || url.GetString().find("chatbot.api.nn-group.com") != kNotFound // chat
       || url.GetString().find("wchat.freshchat.com") != kNotFound // chat
       || url.GetString().find("lpcdn.lpsnmedia.net/le_re/") != kNotFound // chat
       || url.GetString().find("static.userback.io/widget") != kNotFound // chat
       || url.GetString().find("track.freecallinc.com/freecall.js") != kNotFound // chat
       || url.GetString().find("addthis.com/static/layers") != kNotFound // chat
       || url.GetString().find("asset.gomoxie.solutions/concierge/synnex/client/") != kNotFound // chat
       || url.GetString().find("gateway.foresee.com/code/") != kNotFound // chat
       || url.GetString().find("tbcdnwidgetsprod.azureedge.net/widget/") != kNotFound // chat
       || url.GetString().find("/onlinechat/js_chat/chat_functions.js") != kNotFound // chat
       || url.GetString().find("/onlinechat/chat_live_interface.php") != kNotFound // chat
       || url.GetString().find("app.five9.com/consoles/SocialWidget/") != kNotFound // chat
       || url.GetString().find("dragoman.com/livechat/") != kNotFound // chat
       || url.GetString().find("js.usemessages.com/conversations-embed.js") != kNotFound // chat
       || url.GetString().find(".tidiochat.com") != kNotFound // chat
       || url.GetString().find("cdn.chatio-static.com/widget/") != kNotFound // chat
       || url.GetString().find("smilee.io/assets/javascripts/cobrowse.js") != kNotFound // chat
       || url.GetString().find("/javascript/livechat.js") != kNotFound // chat
       || url.GetString().find("vmss.boldchat.com/aid/") != kNotFound // chat
       || url.GetString().find("cdn.elev.io/sdk/bootloader/v4/elevio-bootloader.js") != kNotFound // chat
       || url.GetString().find("service.force.com/embeddedservice/") != kNotFound // chat
       || url.GetString().find("my.salesforce.com/embeddedservice/") != kNotFound // chat
       || url.GetString().find("sidecar.gitter.im/dist/") != kNotFound // chat
       || url.GetString().find("client.crisp.chat") != kNotFound // chat
       || url.GetString().find("snapengage.com/cdn/js/") != kNotFound // chat
       || url.GetString().find("static.goqubit.com/smartserve") != kNotFound // chat
       || url.GetString().find("/jquery.livehelp.js") != kNotFound // chat
       || url.GetString().find("config.gorgias.io") != kNotFound // chat
       || url.GetString().find("chatserver.comm100.com") != kNotFound // chat
       || url.GetString().find("sb.monetate.net/img/") != kNotFound // chat
       || url.GetString().find("realperson.de/system/scripts/loadchatmodul.js") != kNotFound // chat
       || url.GetString().find("beacon-v2.helpscout.net") != kNotFound // chat
       || url.GetString().find("wm-livechat-prod-dot-watermelonmessenger.appspot.com") != kNotFound // chat
       || url.GetString().find("widget.destygo.com/destygo-webchat.js") != kNotFound // chat
       || url.GetString().find("assets.freshservice.com/widget") != kNotFound // chat
       || url.GetString().find("calendly.com/assets/external/widget.js") != kNotFound // chat
       || url.GetString().find("/uisdk/botchat.js") != kNotFound // chat
       || url.GetString().find("chat-widget.thulium.com/app/chat-loader.js") != kNotFound // chat
       || url.GetString().find("assets.kayako.com/messenger") != kNotFound // chat
       || url.GetString().find("static.landbot.io/landbot-widget") != kNotFound // chat
       || url.GetString().find("projects.elitechnology.com/jsprojects/pggm/client") != kNotFound // chat
       || url.GetString().find("humany.net/default/embed.js") != kNotFound // chat
       || url.GetString().find("/js/common/tokywoky-") != kNotFound // chat
       || url.GetString().find("widget.dixa.io/assets/scripts") != kNotFound // chat
       || url.GetString().find("support.qualityunit.com/scripts/button.php") != kNotFound // chat
       || url.GetString().find("/kapturesupport.nojquery.min.js") != kNotFound // chat
       || url.GetString().find("/chat-widget/clientLibs.min.") != kNotFound // chat
       || url.GetString().find("call.chatra.io/chatra.js") != kNotFound // chat
       || url.GetString().find("api.asksid.ai/akzo-webchat") != kNotFound // chat
       || url.GetString().find("/js/chatPanel.js") != kNotFound // chat
       || url.GetString().find("videocall.te-ex.ru/js/richcall.widget.js") != kNotFound // chat
       || url.GetString().find("chatbot.inbenta.com") != kNotFound // chat
       || url.GetString().find("wm-livechat-2-prod-dot-watermelonmessenger.appspot.com") != kNotFound // chat
       || url.GetString().find("static.triptease.io/client-integrations") != kNotFound // chat
       || url.GetString().find("freshdesk.com/widget/freshwidget.js") != kNotFound // chat
       || url.GetString().find("/livehelperchat-master/lhc_web/") != kNotFound // chat
       || url.GetString().find("verbox.ru/support/support.js") != kNotFound // chat
       || url.GetString().find("storage.googleapis.com/livezhat") != kNotFound // chat
       || url.GetString().find("subiz.com/static/js/app.js") != kNotFound // chat
       || url.GetString().find("w.usabilla.com") != kNotFound // chat
       || url.GetString().find("cdn.rlets.com/capture_configs") != kNotFound // chat
       || url.GetString().find("reachlocallivechat.com/scripts/dyns.js") != kNotFound // chat
       || url.GetString().find("webchat.big-box.net/chat") != kNotFound // chat
       || url.GetString().find("cdn.gubagoo.io/toolbars") != kNotFound // chat
       || url.GetString().find("userreport.com/userreport.js") != kNotFound // chat
       || url.GetString().find("widget.alphablues.com/widget/alphachat.js") != kNotFound // chat
       || url.GetString().find("inbenta.com/assets/js/inbenta") != kNotFound // chat
       || url.GetString().find("sdk.inbenta.io/chatbot") != kNotFound // chat
       || url.GetString().find("liveagent.se/scripts/track.js") != kNotFound // chat
       || url.GetString().find("/NetworkContacts.AskMeSEM.WebChat/") != kNotFound // chat
       || url.GetString().find("googleapis.com/snapengage-eu/js") != kNotFound // chat
       || url.GetString().find("messenger.ngageics.com") != kNotFound // chat
       || url.GetString().find("justanswer.com/js/ja-gadget-virtual-assistant") != kNotFound // chat
       || url.GetString().find("par.salesforceliveagent.com") != kNotFound // chat
       || ((url.Host() == "plaisio.gr" || url.Host().find(".plaisio.gr") != kNotFound) && url.GetString().find("scripts/pls.chat") != kNotFound) // chat
       || ((url.Host() == "sainsburysbank.co.uk" || url.Host().find(".sainsburysbank.co.uk") != kNotFound) && url.GetString().find("sa_emb/va.min.js") != kNotFound) // chat
       || ((url.Host() == "vocabulix.com" || url.Host().find(".vocabulix.com") != kNotFound) && url.GetString().find("/contact-us.js") != kNotFound) // chat
       || ((url.Host() == "ibm.com" || url.Host().find(".ibm.com") != kNotFound) && url.GetString().find("/cm-app/latest/cm-app.min.js") != kNotFound) // chat
       || ((url.Host() == "ibm.com" || url.Host().find(".ibm.com") != kNotFound) && url.GetString().find("/common/digitaladvisor/cm-app/") != kNotFound) // chat
       || ((url.Host() == "redmineup.com" || url.Host().find(".redmineup.com") != kNotFound) && url.GetString().find("/helpdesk_widget/widget.js") != kNotFound) // chat
       || ((url.Host() == "ter.sncf.com" || url.Host().find(".ter.sncf.com") != kNotFound) && url.GetString().find("snap.snapcall.io") != kNotFound) // chat
       || ((url.Host() == "website-bereinigung.de" || url.Host().find(".website-bereinigung.de") != kNotFound) && url.GetString().find("chat.website-bereinigung.de/resource.php") != kNotFound) // chat
       || ((url.Host() == "muziker.nl" || url.Host().find(".muziker.nl") != kNotFound) && url.GetString().find("support.muziker.com/scripts/track.js") != kNotFound) // chat
       || ((url.Host() == "digistar.vn" || url.Host().find(".digistar.vn") != kNotFound) && url.GetString().find("/crm/site_button") != kNotFound) // chat
       || ((url.Host() == "analog.com" || url.Host().find(".analog.com") != kNotFound) && url.GetString().find("custom-content-collection") != kNotFound) // chat
       || url.GetString().find("ssl.heureka.cz/direct/i/gjs.php") != kNotFound // rating
       || url.GetString().find("opineo.pl/shop/slider.js") != kNotFound // rating
       || url.GetString().find("https://static.arukereso.hu/widget/presenter.js") != kNotFound // rating
       || url.GetString().find("cpx.smind.si/Log/") != kNotFound // rating
       || url.GetString().find("widget.trustpilot.com") != kNotFound // rating
       || url.GetString().find("dash.reviews.co.uk/widget/float.js") != kNotFound // rating
       || url.GetString().find("dashboard.webwinkelkeur.nl/webshops/sidebar.js") != kNotFound // rating
       || url.GetString().find("staticw2.yotpo.com") != kNotFound // rating
       || url.GetString().find("cdn.trustami.com/widgetapi") != kNotFound // rating
       || url.GetString().find("cdn.ywxi.net/js/") != kNotFound // rating
       || url.GetString().find("monaviscompte.fr/widget") != kNotFound // rating
       || url.GetString().find("nsg.symantec.com/Web/Seal/") != kNotFound // rating
       || url.GetString().find("widget.reviews.co.uk/rich-snippet-reviews-widgets/dist.js") != kNotFound // rating
       || url.GetString().find("static.pazaruvaj.com/widget") != kNotFound // rating
       || url.GetString().find("avis-verifies.com/js/widget") != kNotFound // rating
       || url.GetString().find("cdn.p-n.io/pushly") != kNotFound // push
       || url.GetString().find("app3.emlgrid.com/static/sm.js") != kNotFound // push
       || url.GetString().find("webpush-desktop.chunk.js") != kNotFound // push
       || url.GetString().find("push4site.com/Static/Script/") != kNotFound // push
       || url.GetString().find("cdn.ghostmonitor.com") != kNotFound // push
       || url.GetString().find("notify.hindustantimes.com") != kNotFound // push
       || url.GetString().find("webpush.interia.pl") != kNotFound // push
       || url.GetString().find("cdn.izooto.com/scripts/") != kNotFound // push
       || url.GetString().find("js.pusher.com/") != kNotFound // push
       || url.GetString().find("push-ad.com/integration.php") != kNotFound // push
       || url.GetString().find("cdn.pushassist.com/account/assets/") != kNotFound // push
       || url.GetString().find("gadgets.ndtv.com/static/desktop/js/notification_popup-min.js") != kNotFound // push
       || url.GetString().find("pusherism.com") != kNotFound // push
       || url.GetString().find("pushnest.com") != kNotFound // push
       || url.GetString().find("getpushmonkey.com/sdk/config") != kNotFound // push
       || url.GetString().find("cdn.onesignal.com/sdks/OneSignalSDK.js") != kNotFound // push
       || url.GetString().find("pushpushgo.com/js") != kNotFound // push
       || url.GetString().find("cdn.sendpulse.com") != kNotFound // push
       || url.GetString().find("salesmanago.pl/static/sm.js") != kNotFound // push
       || url.GetString().find("cdn.pushcrew.com") != kNotFound // push
       || url.GetString().find("/streamlined-push-plugin.production.min.js") != kNotFound // push
       || url.GetString().find("app.push-ad.com") != kNotFound // push
       || url.GetString().find("/pushnotification/service-worker-script.js") != kNotFound // push
       || url.GetString().find("/sp-push-worker.js") != kNotFound // push
       || url.GetString().find("95p5qep4aq.com") != kNotFound // push
       || url.GetString().find("snrcdn.net/sdk/") != kNotFound // push
       || url.GetString().find("via.batch.com") != kNotFound // push
       || url.GetString().find("wonderpush.com/sdk/") != kNotFound // push
       || url.GetString().find("clientcdn.pushengage.com") != kNotFound // push
       || url.GetString().find("web-sdk.urbanairship.com/notify/") != kNotFound // push
       || url.GetString().find("api.sociaplus.com") != kNotFound // push
       || url.GetString().find("/plugins/tmx-push/") != kNotFound // push
       || url.GetString().find("/firebase-messaging.js") != kNotFound // push
       || url.GetString().find("pushno.com") != kNotFound // push
       || url.GetString().find("pushwhy.com") != kNotFound // push
       || url.GetString().find("pushame.com") != kNotFound // push
       || url.GetString().find("voirfilms.ws/sw.js") != kNotFound // push
       || url.GetString().find("siteswithcontent.com/js/push") != kNotFound // push
       || url.GetString().find("cdn.moengage.com/webpush") != kNotFound // push
       || url.GetString().find("brandflow.net/static/general/push-init-code.js") != kNotFound // push
       || url.GetString().find("static.cleverpush.com/channel/loader") != kNotFound // push
       || url.GetString().find("static.getback.ch/clients") != kNotFound // push
       || url.GetString().find("/PushNotifications.") != kNotFound // push
       || url.GetString().find("cdn.pushowl.com/sdks") != kNotFound // push
       || url.GetString().find("accengage.net/pushweb/") != kNotFound // push
       || url.GetString().find("cdn.foxpush.net/sdk/foxpush_SDK") != kNotFound // push
       || url.GetString().find("js.appboycdn.com/web-sdk/") != kNotFound // push
       || url.GetString().find("cdn.taboola.com/libtrc/tmg-network/loader.js") != kNotFound // push
       || url.GetString().find("/js/push_subscription.js") != kNotFound // push
       || url.GetString().find("pushwoosh.com/webpush") != kNotFound // push
       || url.GetString().find("push_service-worker.js") != kNotFound // push
       || url.GetString().find("0_ghpush_client.js") != kNotFound // push
       || url.GetString().find("pastoupt.com/ntfc.php") != kNotFound // push
       || url.GetString().find("pushsar.com/ntfc.php") != kNotFound // push
       || url.GetString().find("sdk.jeeng.com") != kNotFound // push
       || url.GetString().find("gstatic.com/firebasejs/") != kNotFound // push
       || url.GetString().find("d3bo67muzbfgtl.cloudfront.net/edrone") != kNotFound // push
       || ((url.Host() == "pinterest.com" || url.Host().find(".pinterest.com") != kNotFound) && url.GetString().find("/sw.js") != kNotFound) // push
       || ((url.Host() == "spartanien.de" || url.Host().find(".spartanien.de") != kNotFound) && url.GetString().find("/public/spartanien/js/sw_handler") != kNotFound) // push
       || ((url.Host() == "rt.com" || url.Host().find(".rt.com") != kNotFound) && url.GetString().find("/pushes/notification.js") != kNotFound) // push
       || ((url.Host() == "mitula.pt" || url.Host().find(".mitula.pt") != kNotFound) && url.GetString().find("/js/subscriber") != kNotFound) // push
       || ((url.Host() == "alibaba.com" || url.Host().find(".alibaba.com") != kNotFound) && url.GetString().find("/firebase.js") != kNotFound) // push
       || ((url.Host() == "1337x.is" || url.Host().find(".1337x.is") != kNotFound) && url.GetString().find("/sw.js") != kNotFound) // push
       || ((url.Host() == "1337x.to" || url.Host().find(".1337x.to") != kNotFound) && url.GetString().find("/sw.js") != kNotFound) // push
       || ((url.Host() == "ndtv.com" || url.Host().find(".ndtv.com") != kNotFound) && url.GetString().find("push-main.js") != kNotFound) // push
       || ((url.Host() == "hardwarezone.com.sg" || url.Host().find(".hardwarezone.com.sg") != kNotFound) && url.GetString().find("/js/adNotice.js") != kNotFound) // push
       || ((url.Host() == "tut.by" || url.Host().find(".tut.by") != kNotFound) && url.GetString().find("/push/") != kNotFound) // push
       || ((url.Host() == "azoresgetaways.com" || url.Host().find(".azoresgetaways.com") != kNotFound) && url.GetString().find("/firebase.min.js") != kNotFound) // push
       || ((url.Host() == "hoerbuch.us" || url.Host().find(".hoerbuch.us") != kNotFound) && url.GetString().find("client-.js") != kNotFound) // push
       || url.GetString().find("/geoPosition.min.js") != kNotFound // location
       || url.GetString().find("stat.profession.hu/static/js/geoPosition.js") != kNotFound // location
       || url.GetString().find("nero.live/tags/mwa.min.js") != kNotFound // location
       || url.GetString().find("z.moatads.com") != kNotFound // location
       || url.GetString().find("wonderpush.com/sdk/") != kNotFound // location
       || url.GetString().find("abs.proxistore.com") != kNotFound // location
       || url.GetString().find("cdn.hexago.io/tag/js/hexago.min.js") != kNotFound // location
       || url.GetString().find("/typo3temp/compressor/geoloc-") != kNotFound // location
       || url.GetString().find("/wp-content/plugins/strathcom-personalization/") != kNotFound // location
       || url.GetString().find("/web/modules/gps_location.js") != kNotFound // location
       || url.GetString().find("/lib/geoPosition/geoPosition.js") != kNotFound // location
       || ((url.Host() == "byggmax.no" || url.Host().find(".byggmax.no") != kNotFound) && url.GetString().find("/Byggmax_Geolocation/js/closest-store-selector.js") != kNotFound) // location
       || ((url.Host() == "dhl.de" || url.Host().find(".dhl.de") != kNotFound) && url.GetString().find("/clientlibs/foundation/personalization/") != kNotFound) // location
       || ((url.Host() == "sat24.com" || url.Host().find(".sat24.com") != kNotFound) && url.GetString().find("/sat24mylocation.") != kNotFound) // location
       || ((url.Host() == "mcdonalds.ru" || url.Host().find(".mcdonalds.ru") != kNotFound) && url.GetString().find("api-maps.yandex.ru") != kNotFound) // location
       || ((url.Host() == "magniflex.cz" || url.Host().find(".magniflex.cz") != kNotFound) && url.GetString().find("nearest-place.js") != kNotFound) // location
       || ((url.Host() == "intesasanpaolo.com" || url.Host().find(".intesasanpaolo.com") != kNotFound) && url.GetString().find("nearestFilialeService.js") != kNotFound) // location
       || ((url.Host() == "reseau-canope.fr" || url.Host().find(".reseau-canope.fr") != kNotFound) && url.GetString().find("/atelier.min.js") != kNotFound) // location
       || url.GetString().find("advinapps.com/ads-async.js") != kNotFound // app
       || url.GetString().find("cdn.branch.io/branch-latest.min.js") != kNotFound // app
       || url.GetString().find("browser-update.org/update.show.min.js") != kNotFound // app
       || url.GetString().find("js.convertflow.co/production/websites") != kNotFound // app
       || ((url.Host() == "mosalingua.com" || url.Host().find(".mosalingua.com") != kNotFound) && url.GetString().find("/jquery.bxSlider.min.js") != kNotFound) // app
       || ((url.Host() == "vontobel.com" || url.Host().find(".vontobel.com") != kNotFound) && url.GetString().find("NotificationDisclaimerControl.js") != kNotFound) // app
       || ((url.Host() == "designtaxi.com" || url.Host().find(".designtaxi.com") != kNotFound) && url.GetString().find("fancy-bar.js") != kNotFound) // app
       || url.GetString().find("translate.googleapis.com/element/TE_") != kNotFound // translation
       || url.GetString().find("/wp-content/plugins/google-language-translator/") != kNotFound // translation
       || url.GetString().find("/back-to-top.js") != kNotFound // top
       || url.GetString().find("/wp-content/plugins/hms-navigationarrows/") != kNotFound // top
       || url.GetString().find("/scroll-to-top.min.js") != kNotFound // top
       || url.GetString().find("/catchresponsive-scrollup.min.js") != kNotFound // top
       || url.GetString().find("/wp-content/plugins/jcwp-scroll-to-top/") != kNotFound // top
       || url.GetString().find("apps.veedio.it/js/videobox") != kNotFound // video
       || url.GetString().find("/responsive-player/video-feature-sticky.js") != kNotFound // video
       || url.GetString().find("s-pt.ppstatic.pl/p/js/regionalne/plywajace_wideo.js") != kNotFound // video
       || url.GetString().find("/js/compiled/atoms/article/sticky-video.js") != kNotFound // video
       || url.GetString().find("sdk.digitalbees.it/jssdk.js") != kNotFound // video
       || ((url.Host() == "dailymail.co.uk" || url.Host().find(".dailymail.co.uk") != kNotFound) && url.GetString().find("mol-adverts.js") != kNotFound) // video
       || url.GetString().find("w.usabilla.com") != kNotFound // signup
       || url.GetString().find("cdn.tinypass.com/api/tinypass.min.js") != kNotFound // subscribe
       || url.GetString().find("tag.rightmessage.com") != kNotFound // subscribe
       || (url.GetString().find("&sw=") != kNotFound && url.GetString().find("&sh=") != kNotFound && url.GetString().find("&sah=") != kNotFound && url.GetString().find("&ww=") != kNotFound && url.GetString().find("&wh=") != kNotFound && url.GetString().find("&pl=") != kNotFound)
       || url.GetString().find("&zone_id=") != kNotFound
       || url.GetString().find("/zone?pub=") != kNotFound
       || url.GetString().find(".php?OAID=") != kNotFound
       || url.GetString().find("/jump/next.php?r=") != kNotFound
       || url.GetString().find("improving.duckduckgo.com") != kNotFound
       || (url.GetString().find("?key=") != kNotFound && url.GetString().find("&uuid=") != kNotFound)
       || (url.GetString().find("&id=") != kNotFound && url.GetString().find("&lm=") != kNotFound && url.GetString().find("&ts=") != kNotFound && url.GetString().find("&dn=") != kNotFound)
       || (url.GetString().find("&id=") != kNotFound && url.GetString().find("&dn=") != kNotFound && url.GetString().find("&c=") != kNotFound && url.GetString().find("&r=") != kNotFound)
       || ((url.Host() == "latimes.com" || url.Host().find(".latimes.com") != kNotFound) && url.GetString().find("tribdss.com/meter/assets/latarc-reaction") != kNotFound) // subscribe
      )
      {
        return ResourceRequestBlockedReason::kInspector;
      }
    }
  }
  if (GetSubresourceFilter()) {
    if (!GetSubresourceFilter()->AllowLoad(url, request_destination,
                                           reporting_disposition)) {
       if (!Url().IsNull() && !Url().Host().IsNull() && (Url().Host().find("bild.de") != kNotFound
           || Url().Host().find("postimees.ee") != kNotFound
           || Url().Host().find("grammarly.com") != kNotFound
           || Url().Host().find("espn.com") != kNotFound))
          return std::nullopt;
      if (!(url.IsNull()) && !(url.Host().IsNull()) && !(url.Query().IsNull()) && !(url.GetPath()).IsNull() && !(url.GetString().IsNull())) {
      if (url.Host().find("api.ero-advertising.com") != kNotFound && url.GetPath().find("get.php") != kNotFound)
      {
          return std::nullopt;
      }
      if (url.Host().find("xvideos-cdn.com") != kNotFound)
      {
          return std::nullopt;
      }
      }
      return ResourceRequestBlockedReason::kSubresourceFilter;
    }
  }

  return std::nullopt;
}

void BaseFetchContext::Trace(Visitor* visitor) const {
  visitor->Trace(fetcher_properties_);
  visitor->Trace(console_logger_);
  FetchContext::Trace(visitor);
}

}  // namespace blink
