import os
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy.engine import URL


load_dotenv()


@dataclass(frozen=True)
class Settings:
    mysql_host: str = os.getenv("MYSQL_HOST", "localhost")
    mysql_port: int = int(os.getenv("MYSQL_PORT", "3306"))
    mysql_database: str = os.getenv("MYSQL_DATABASE", "netpulse")
    mysql_user: str = os.getenv("MYSQL_USER", "netpulse_user")
    mysql_password: str = os.getenv("MYSQL_PASSWORD", "")
    database_url: str = os.getenv("DATABASE_URL") or URL.create(
        drivername="mysql+pymysql",
        username=mysql_user,
        password=mysql_password,
        host=mysql_host,
        port=mysql_port,
        database=mysql_database,
    ).render_as_string(hide_password=False)


settings = Settings()
