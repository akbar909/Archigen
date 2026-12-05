# pyrefly: ignore [missing-import]
import re
import click
from flask import Flask, jsonify
from flask_cors import CORS

from config import ALLOWED_ORIGINS, DEBUG, HOST, PORT
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.chat import chat_bp
from routes.guest_samples import guest_samples_bp
from utils.db import get_db
from utils.gemini import GeminiSchemaValidationError
from utils.s3_storage import configure_bucket_cors
from utils.guest_sessions import GuestError
from utils.guest_storage import cleanup_expired_guests

CORS_ORIGIN_PATTERNS = [
    re.compile(r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$"),
]
ALL_ALLOWED_ORIGINS = list(ALLOWED_ORIGINS) + CORS_ORIGIN_PATTERNS


def create_app() -> Flask:
    app = Flask(__name__)
    CORS(
        app,
        resources={r"/*": {"origins": ALL_ALLOWED_ORIGINS}},
        supports_credentials=True,
        methods=["GET", "HEAD", "POST", "OPTIONS", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
    )

    # Register blueprints
    app.register_blueprint(admin_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api")
    app.register_blueprint(chat_bp, url_prefix="/api")
    app.register_blueprint(guest_samples_bp, url_prefix="/api")

    @app.errorhandler(GuestError)
    def handle_guest_error(exc):
        return jsonify({"success": False, "error": str(exc)}), exc.status

    @app.cli.command("cleanup-guests")
    def cleanup_guests():
        """Remove expired guest projects, versions, and generated models."""
        click.echo(f"Cleaned up {cleanup_expired_guests()} guest sessions.")

    # Initialize db and S3 bucket CORS
    try:
        get_db()
        print("Database connected successfully!")
    except Exception as e:
        # Keep app running; endpoints will surface errors
        print(f"Failed to connect to database: {e}")
        pass

    try:
        configure_bucket_cors()
    except Exception:
        pass

    @app.get("/health")
    def health_check():
        return jsonify({"status": "ok"}), 200

    @app.get("/")
    def root():
        # Provide a simple landing payload so hitting '/' doesn't 404
        return jsonify({
            "status": "ok",
            "message": "ArchiGen API is running",
            "endpoints": ["/health", "/api/auth/login", "/api/auth/register",
                    "/api/chat", "/api/history",
                    "/api/projects", "/api/projects/<id>", "/api/projects/<id>/generate",
                    "/api/projects/<id>/versions", "/api/versions/<id>"],
        }), 200

    @app.errorhandler(GeminiSchemaValidationError)
    def handle_gemini_schema_validation_error(exc):
        return jsonify({"success": False, "error": str(exc)}), 422

    @app.errorhandler(Exception)
    def handle_generic_exception(exc):
        import traceback
        print(f"[ERROR] Uncaught exception: {exc}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(exc)}), 500

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host=HOST, port=PORT, debug=DEBUG)
