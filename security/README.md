# Optional local reverse proxy

This is a backend handoff, not an automatic application change. Nothing starts or
deploys this proxy by importing the UI. It adds a browser request boundary and
response policy around the existing five-step interface. It does not make an
application unhackable or authenticate users.

## Exact local contract

| Setting | Value |
| --- | --- |
| Browser URL | `http://localhost:8080` |
| Proxy listeners | IPv4 and IPv6 loopback only, port 8080 |
| Backend upstream | `http://127.0.0.1:5000`, supplied by the backend developer |
| Accepted Host | `localhost:8080` only |
| Sensitive requests | All methods except GET, HEAD, OPTIONS; all methods on normalized `/start`, `/save`, `/submit`, `/firewallantivirus`, `/update`, `/access`, including their trailing-slash variants |
| Accepted source for sensitive requests | Exact `Origin: http://localhost:8080`; only when Origin is absent, a Referer beginning `http://localhost:8080/` |
| Fetch Metadata | If supplied on a sensitive request, `Sec-Fetch-Site` must be `same-origin` |
| Missing source | 403 for sensitive requests, including typed/bookmarked state-changing or device-check URLs |
| Wrong Host | 421 |

An invalid or `null` Origin cannot fall back to a valid Referer. Another local
port, an IP alias, a hostname suffix, and a same-site sibling origin do not match.
An exact Host check reduces DNS-rebinding exposure at the proxy. Command-line
clients can forge these headers, so the checks are not authentication.

The current form flow is preserved: same-origin `POST /section/0` may redirect to
`GET /save` or `GET /submit`; the browser's same-origin Referer supplies the source
check on that GET. `strict-origin-when-cross-origin` retains the full Referer for
same-origin requests. Privacy tools that remove both Origin and Referer will cause
sensitive actions to fail closed. Do not relax the allowlist to fix that symptom.
The same-origin Continue-to-questions link supplies a Referer for `/start`, whose
existing GET view initializes or restores missing answer state. The backend should replace all three
state-changing GET routes with POST plus CSRF tokens.

The route inventory also identifies `/firewallantivirus`, `/update` and `/access`
as GET views that launch PowerShell or read device configuration. Those requests
are source-gated, including HEAD, because a foreign page should not trigger device
work simply by loading a URL. The normal same-origin Run buttons still fetch these
routes. `/scan` itself remains ordinary navigation and does not run a check.
Questionnaire GETs and result/report pages read assessment data; this proxy does
not supply the missing application-level authorization for those reads.

## Windows local setup, owned by the backend teammate

Use a maintained NGINX build from the [official download page](https://nginx.org/en/download.html)
with `proxy_cookie_flags` support (introduced in 1.19.3). The version floor is a
syntax requirement, not a recommendation to install an old release. NGINX's
[Windows documentation](https://nginx.org/en/docs/windows.html) calls its native
Windows port beta; this configuration is for a local demonstration, not a
Windows production hosting recommendation.

Start the existing backend with its documented setup, bound to loopback. Then,
from PowerShell, replace the two paths below with actual directories:

```powershell
$nginxDirectory = 'C:/tools/nginx'
$projectDirectory = 'C:/projects/Safeguard-Audit'
$nginxConfig = "$projectDirectory/security/nginx/local.conf"
$nginxPrefix = "$nginxDirectory/"
New-Item -ItemType Directory -Force -Path "$nginxDirectory/logs", "$nginxDirectory/temp/client_body", "$nginxDirectory/temp/proxy" | Out-Null
& "$nginxDirectory/nginx.exe" -p $nginxPrefix -c $nginxConfig -t
if ($LASTEXITCODE -ne 0) { throw 'NGINX configuration validation failed.' }
& "$nginxDirectory/nginx.exe" -p $nginxPrefix -c $nginxConfig
```

Visit **http://localhost:8080**, not port 5000 and not `127.0.0.1:8080`. Test Start,
Scan, Questions, Results, Report, including Save/Submit and print. No automatic
Windows checks are invoked by the proxy tests. If the machine has IPv6 disabled,
the backend maintainer may remove only the `[::1]` listener and use IPv4 localhost;
keep the fixed browser-origin and Host checks intact.

To validate a changed config and reload, run `-t` first, then the same command with
`-s reload`. To stop this instance gracefully:

```powershell
& "$nginxDirectory/nginx.exe" -p $nginxPrefix -c $nginxConfig -s quit
```

NGINX uses forward slashes in config paths. Logs live under its chosen prefix.
Access logs omit query strings, cookies and request bodies; handle error logs as
potentially sensitive and set retention/access permissions with the backend owner.

## What the browser policy adds

The enforced CSP permits scripts, styles, images, fonts, fetches, and form targets
from the same origin only. It denies framing, plugins and base-URL overrides, and
does not permit inline JavaScript or inline styles. The current UI uses external
`main.css`, `report.css` and `script.js`. `X-Frame-Options: DENY` supplies a legacy
framing defense. Other headers prevent MIME sniffing, restrict referrer leakage,
disable unused device permissions, and request no caching of assessment pages.
Any upstream CSP remains in effect as an additional policy.

The proxy strips upstream CORS permissions and overwrites forwarded identity/host
headers instead of accepting client-supplied forwarding chains. The default Flask
`session` cookie gets HttpOnly and SameSite=Strict. This local HTTP example does
not add Secure; the production backend must set Secure once HTTPS is configured.
If the backend renames its cookie, update and test that exact cookie name too.

Body size and connection timeouts provide modest resource bounds. They are not
proof of memory safety, load capacity or denial-of-service resistance. The read
timeout is an interval between reads, not a total execution deadline.

## Limits and production prerequisites

**Direct access to port 5000 bypasses every proxy check.** Loopback binding alone
does not stop a browser on that same machine from reaching the backend. For an
enforced boundary, the backend developer must isolate its listener so only the
proxy can reach it (for example a suitable private network/socket arrangement),
or independently enforce the same request and Host restrictions in the app.
The test suite explicitly demonstrates this bypass using a disposable mock.

The existing backend also needs its own secret management, debug-off deployment,
authentication, per-assessment authorization, CSRF tokens and input validation.
The proxy does not conceal Flask client-session contents, fix existing data
ownership, protect a compromised same-origin script, or protect a hostile local
process. Safe-method routes outside the explicit sensitive-path list do not
receive the sensitive-source gate; inventory and protect any additional side
effects before deployment. A trusted source header is not proof of user consent
or identity; the backend must still authorize checks and assessments itself.

For deployment beyond a single-user local demonstration, the backend owner must
provide a controlled hostname and valid certificate, terminate HTTPS, configure
the fixed HTTPS Origin/Referer/Host constants and forwarded scheme consistently,
enable Secure session cookies, decide HSTS after HTTPS is working, isolate the
upstream, and use a suitable production WSGI server with debug disabled. Trust
proxy headers only from the known proxy hop. Do not expose this local config by
changing `listen` to a public interface. No certificates, firewall changes or
production deployment are included here.

## Verification

Run `python proxy_checks/run.py` with a real `nginx` binary on PATH, or supply
`--nginx /absolute/path/to/nginx`. The harness starts NGINX on a disposable local
port with a separate disposable mock HTTP upstream. It substitutes ports only;
it never imports Flask, touches MySQL, runs Windows scans or connects to the real
application. It checks accepted forms/scans, save/submit redirects, rejected
source/Host combinations, normalized paths, headers, cookie flags, forwarded
header replacement and the direct-upstream limitation.

The script exits nonzero when NGINX is missing. A Python syntax check alone is not
a proxy pass. `--report /path/report.json` records the source configuration hash,
NGINX version and test outcome.

For Chromium compatibility under the actual proxy policy, install the versions in
`frontend_checks/package.json` and `frontend_checks/requirements.txt`, and install
the official Playwright Chromium build as shown in the CI workflow. Then run:

```sh
python frontend_checks/render_fixtures.py --out /tmp/proxy-rendered
python proxy_checks/run.py --report /tmp/proxy-evidence/http-policy.json \
  --browser --rendered /tmp/proxy-rendered \
  --browser-report /tmp/proxy-evidence/browser-policy.json
```

Browser mode serves real runtime templates and static assets through NGINX with
synthetic local form handlers and scan text. It follows Start, Scan, four native
question forms, Results and Report; checks theme, required validation, Save and
Submit redirects, the protected Continue link, CSS/JavaScript compatibility, and
the print button's `window.print` call using a spy (no PDF-generation claim).
It requires zero unexpected CSP violations in that flow. Separate controlled
negative pages then verify that another local origin cannot supply a script or
form target, and cannot frame the protected report. The negative targets are
disposable and never contact a third-party site. A 90-second browser deadline and
100-second subprocess deadline bound this check.

This proves frontend compatibility with the policy, not backend correctness:
report answers are fixed fixtures and the mock does not persist an assessment.
Runtime fixtures are used because the renderer's separate preview decoration
contains an inline style; that generated preview decoration is not production UI.

The separate `proxy-security-checks` GitHub workflow installs Ubuntu's official
NGINX package, the existing pinned frontend dependencies and official Chromium,
then runs both checks and uploads separate HTTP/browser evidence. Its result applies
to that Linux NGINX build; the backend teammate must still validate their selected
Windows binary and the real application's browser flow before enabling it.

## Primary references

- [OWASP CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html): source-origin checks, Fetch Metadata fallback, same-site trust and unsafe legacy GETs.
- [Flask security considerations](https://flask.palletsprojects.com/en/stable/web-security/): CSRF, response headers, session cookies, resource limits and trusted hosts.
- [NGINX proxy module](https://nginx.org/en/docs/http/ngx_http_proxy_module.html): fixed upstreams, forwarded headers, cookie flags and timeout semantics.
- [NGINX map module](https://nginx.org/en/docs/http/ngx_http_map_module.html): exact string maps and the anchored Referer authority check.
- [NGINX headers module](https://nginx.org/en/docs/http/ngx_http_headers_module.html): `always` and header inheritance.
