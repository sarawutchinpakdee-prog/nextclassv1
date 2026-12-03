from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables or a .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Next Class — Smart Academic Timetable System"
    app_version: str = "1.3.1"
    # Phase 5: development | production. In production the API refuses to start without ADMIN_TOKEN and
    # VIEWER_TOKEN (dev-mode X-Role headers are never accepted), hides /docs unless ENABLE_DOCS=true,
    # and never returns internal error details.
    environment: str = "development"
    enable_docs: bool | None = None
    log_level: str = "INFO"
    # Phase 5: optional single-service deployment — when set to the built frontend folder (frontend/dist),
    # the API also serves the web app (same origin: no CORS, refresh on any route works).
    frontend_dist: str = ""
    database_url: str = "sqlite:///./next_class.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Optional regex for extra allowed origins, e.g. Vercel preview deployments: https://next-class-.*\.vercel\.app
    cors_origin_regex: str = ""
    max_upload_mb: int = 5

    # ---- Phase 3: access control (API tokens). Leave both empty for local development only (see auth.py).
    admin_token: str = ""
    viewer_token: str = ""
    # ---- User accounts (admin / teacher / student / viewer) with username + password login.
    # JWT_SECRET signs login tokens. Empty = a random secret is generated once and kept in backend/.jwt_secret
    # (fine for one local machine; set it explicitly in production, >= 32 characters).
    jwt_secret: str = ""
    jwt_expire_minutes: int = 480                   # a login lasts 8 hours
    bcrypt_rounds: int = 12                         # password hashing cost
    login_max_failures: int = 5                     # wrong passwords before an account is locked ...
    login_lock_minutes: int = 15                    # ... for this long
    login_ip_max_failures: int = 30                 # wrong logins from one IP address per lock window
    # Self-registration on the login page: students can sign in at once, teachers wait for an Admin to approve.
    # Empty = on for local development, OFF in production (anyone who can reach a public server could sign up).
    # Set ALLOW_REGISTRATION=true on the server to turn it on there.
    allow_registration: bool | None = None
    register_ip_max_per_hour: int = 100             # new registrations from one IP address per hour (a whole school NAT)
    # First Admin on a host without a shell (Render free, Railway): created at startup ONLY while the database has
    # no accounts yet, and must change the password at the first login. Remove both values after the first login.
    initial_admin_username: str = ""
    initial_admin_password: str = ""
    # ---- Phase 3: AI Copilot. The key is read from the environment only and never logged or stored.
    ai_provider: str = "auto"            # auto | gemini | openai_compatible | rule_based
    # OpenAI-compatible service (POST {AI_BASE_URL}/chat/completions with "Authorization: Bearer <AI_API_KEY>"), e.g. tokenme
    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ai_timeout_seconds: float = 30.0
    ai_json_mode: bool = False           # also send response_format=json_object (only if the service supports it)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout_seconds: float = 30.0

    # ---- Phase 4: what a Viewer may do (Admin can always do everything).
    viewer_export_formats: str = "csv,pdf"          # comma list of csv | xlsx | pdf
    viewer_analytics_sections: str = "group,room,quality"   # comma list of group | teacher | room | quality
    share_default_days: int = 120                   # default QR link lifetime (days)

    @property
    def viewer_export_list(self) -> list[str]:
        return [x.strip().lower() for x in self.viewer_export_formats.split(",") if x.strip()]

    @property
    def viewer_analytics_list(self) -> list[str]:
        return [x.strip().lower() for x in self.viewer_analytics_sections.split(",") if x.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in ("production", "prod")

    @property
    def registration_enabled(self) -> bool:
        return (not self.is_production) if self.allow_registration is None else self.allow_registration

    @property
    def docs_enabled(self) -> bool:
        return (not self.is_production) if self.enable_docs is None else self.enable_docs

    def production_problems(self) -> list[str]:
        """Settings that make a production deployment unsafe (checked at startup)."""
        out = []
        # Either user accounts (JWT_SECRET) or the two static API tokens must protect the API.
        if not self.jwt_secret and (not self.admin_token or not self.viewer_token):
            out.append("ต้องตั้ง JWT_SECRET (สำหรับบัญชีผู้ใช้) หรือ ADMIN_TOKEN และ VIEWER_TOKEN ทั้งคู่")
        if self.jwt_secret and len(self.jwt_secret) < 32:
            out.append("JWT_SECRET ต้องยาวอย่างน้อย 32 ตัวอักษร")
        if bool(self.admin_token) != bool(self.viewer_token):
            out.append("ADMIN_TOKEN และ VIEWER_TOKEN ต้องตั้งค่าทั้งคู่ (หรือไม่ตั้งทั้งคู่)")
        for name, tok in (("ADMIN_TOKEN", self.admin_token), ("VIEWER_TOKEN", self.viewer_token)):
            if tok and len(tok) < 16:
                out.append(f"{name} ต้องยาวอย่างน้อย 16 ตัวอักษร")
        if self.admin_token and self.admin_token == self.viewer_token:
            out.append("ADMIN_TOKEN ต้องไม่ซ้ำกับ VIEWER_TOKEN")
        if self.initial_admin_password and len(self.initial_admin_password) < 12:
            out.append("INITIAL_ADMIN_PASSWORD ต้องยาวอย่างน้อย 12 ตัวอักษร")
        if "*" in self.cors_origin_list:
            out.append("CORS_ORIGINS ห้ามใช้ '*' ใน production")
        return out

    @property
    def cors_origin_list(self) -> list[str]:
        # a pasted "https://x.vercel.app/" must still match the browser's Origin header (no trailing slash)
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
