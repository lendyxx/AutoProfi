import os
from datetime import datetime, timezone
from decimal import Decimal

from flask import Flask, jsonify, render_template, request

from config import Config, validate_config
from app import csrf, presenters, repository, security
from app.routes.requests import requests_bp
from app.routes.clients import clients_bp
from app.routes.vehicles import vehicles_bp
from app.routes.work_catalog import work_catalog_bp
from app.routes.parts import parts_bp
from app.routes.employees import employees_bp
from app.routes.reports import reports_bp
from app.routes.auth import auth_bp

PUBLIC_ENDPOINTS = {
    "auth.login",
    "auth.register",
    "auth.create_session",
    "auth.logout",
    "static",
}


def create_app():
    validate_config()

    application = Flask(__name__)
    application.config.from_object(Config)
    application.jinja_env.filters["money"] = presenters.money
    application.jinja_env.filters["date"] = presenters.date

    for blueprint in (
        requests_bp, clients_bp, vehicles_bp, work_catalog_bp,
        parts_bp, employees_bp, reports_bp, auth_bp
    ):
        application.register_blueprint(blueprint)

    @application.context_processor
    def inject_helpers():
        return {
            "csrf_token": csrf.csrf_token,
            "current_user": security.current_user,
            "role_name": presenters.role_name,
            "can": lambda action: security.can(security.current_user(), action),
        }

    @application.before_request
    def enforce_security():
        endpoint = request.endpoint
        if endpoint is None or endpoint in PUBLIC_ENDPOINTS:
            return csrf.enforce_csrf()

        # Маршрут без явной проверки прав считается закрытым (deny by default).
        view = application.view_functions.get(endpoint)
        if view is None or not getattr(view, "_required_action", None):
            return security.forbidden()

        if security.current_user() is None:
            return security.unauthorized()

        return csrf.enforce_csrf()

    @application.after_request
    def no_cache(response):
        if response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @application.errorhandler(403)
    def forbidden(error):
        return render_template("403.html"), 403

    @application.errorhandler(404)
    def not_found(error):
        return render_template(
            "error.html",
            code=404,
            title="Страница не найдена",
            message="Проверьте адрес или вернитесь на главную панель."
        ), 404

    @application.errorhandler(500)
    def server_error(error):
        application.logger.exception("Внутренняя ошибка сервера")
        return render_template(
            "error.html",
            code=500,
            title="Ошибка сервера",
            message="Попробуйте обновить страницу. Если ошибка повторится, обратитесь к администратору."
        ), 500

    @application.errorhandler(401)
    def unauthorized(error):
        if security.wants_json():
            return jsonify({"error": "Требуется авторизация"}), 401
        return render_template("403.html"), 401

    @application.route("/")
    @security.require_action("dashboard.view")
    def dashboard():
        items = [presenters.enrich_request(doc) for doc in repository.docs("requests")]
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        revenue = sum(
            (
                Decimal(str(payment.get("amount", "0")))
                for payment in repository.docs("payments")
                if str(payment.get("paid_at", ""))[:7] == month
            ),
            Decimal("0")
        )
        stats = {
            "total_requests": len(items),
            "in_progress": sum(1 for i in items if i["status"] == "В работе"),
            "waiting": sum(1 for i in items if i["status"] == "Ожидает согласования"),
            "revenue": revenue,
        }
        items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return render_template(
            "dashboard.html",
            stats=stats,
            requests=items[:5]
        )

    return application


app = create_app()


if __name__ == "__main__":
    # debug включается только явной переменной окружения в локальной разработке.
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=os.getenv("FLASK_DEBUG") == "1"
    )
