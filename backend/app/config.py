from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    fyers_app_id: str = ""
    fyers_app_secret: str = ""
    fyers_redirect_uri: str = ""
    fyers_access_token: str = ""
    database_url: str = ""
    cron_secret: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
