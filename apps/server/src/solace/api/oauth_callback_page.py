import html

from fastapi.responses import HTMLResponse

from solace.services.mcp_oauth import OAuthCallbackResult


def render_oauth_callback_html(result: OAuthCallbackResult) -> HTMLResponse:
    """Render the OAuth popup completion page (auto-closes on success)."""
    safe_title = html.escape(result.title)
    safe_message = html.escape(result.message)
    accent = "#C0261D" if result.is_error else "#007AFF"
    bg_tint = "#FFEBEA" if result.is_error else "#EEF5FF"
    icon = "!" if result.is_error else "&#10003;"
    auto_close = (
        ""
        if result.is_error
        else "<script>setTimeout(function() { window.close(); }, 600);</script>"
    )

    doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title} — solace-ai</title>
  <style>
    body {{
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #EEF1F6;
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
      color: #1D1D1F;
    }}
    .card {{
      max-width: 380px;
      margin: 24px;
      padding: 28px 28px 24px;
      text-align: center;
      background: #FFFFFF;
      border-radius: 20px;
      box-shadow: 0 12px 36px rgba(15, 23, 42, 0.08), 0 0 0 1px rgba(0, 0, 0, 0.06);
    }}
    .badge {{
      width: 44px;
      height: 44px;
      margin: 0 auto 14px;
      border-radius: 999px;
      display: flex;
      align-items: center;
      justify-content: center;
      background: {bg_tint};
      color: {accent};
      font-size: 22px;
      font-weight: 600;
    }}
    h1 {{ margin: 0 0 8px; font-size: 17px; font-weight: 600; letter-spacing: -0.015em; }}
    p {{ margin: 0; font-size: 13px; line-height: 1.5; color: #6E6E73; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">{icon}</div>
    <h1>{safe_title}</h1>
    <p>{safe_message}</p>
  </div>
  {auto_close}
</body>
</html>"""

    return HTMLResponse(
        content=doc,
        status_code=400 if result.is_error else 200,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )
