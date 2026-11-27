"""Production entry point (gunicorn wsgi:app). Trusts one reverse proxy (Hugging Face / Render / Nginx)
so canonical URLs, the sitemap and redirects use the public https address."""
import logging

from werkzeug.middleware.proxy_fix import ProxyFix

from backend.app import create_app

logging.basicConfig(level=logging.INFO)
app = create_app()
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
