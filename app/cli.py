"""Flask CLI 命令:数据库初始化 / 管理员种子 / 建用户。"""

from __future__ import annotations

import click
from flask.cli import with_appcontext

from config import settings


def register_cli(app) -> None:
    from app.extensions import db

    @app.cli.command("init-db")
    @with_appcontext
    def init_db() -> None:
        """按模型建表(开发环境首选;生产可用 flask db upgrade)。"""
        import app.models  # noqa: F401 - 触发模型注册

        db.create_all()
        click.echo("✔ 数据库表已创建(users / datasets / pipeline_runs)")

    @app.cli.command("seed-admin")
    @with_appcontext
    def seed_admin() -> None:
        """按 .env 的 ADMIN_USERNAME/ADMIN_PASSWORD 创建初始管理员。"""
        from app.models import User
        from config import is_weak_password

        if is_weak_password(settings.admin_password):
            raise click.ClickException(
                "ADMIN_PASSWORD 为空或弱口令,请先在 .env 中设置为强密码后再创建管理员"
            )

        username = settings.admin_username
        if db.session.query(User).filter_by(username=username).first():
            click.echo(f"管理员 {username} 已存在,跳过")
            return
        user = User(username=username, display_name="管理员", is_admin=True)
        user.set_password(settings.admin_password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"✔ 已创建管理员 {username}(请在登录后立即修改密码)")

    @app.cli.command("create-user")
    @click.argument("username")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option("--admin", is_flag=True, default=False, help="是否创建为管理员")
    @with_appcontext
    def create_user(username: str, password: str, admin: bool) -> None:
        """创建普通用户。"""
        from app.models import User

        if db.session.query(User).filter_by(username=username).first():
            raise click.ClickException(f"用户 {username} 已存在")
        user = User(username=username, display_name=username, is_admin=admin)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"✔ 已创建用户 {username}")
