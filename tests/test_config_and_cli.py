"""Конфигурация и CLI: валидация аргументов и отсутствующих переменных."""

from __future__ import annotations

import zoneinfo
from pathlib import Path

import pytest

from tg_ai_admin import cli
from tg_ai_admin.config import ConfigError, load_settings
from tg_ai_admin.scheduler.cron import InvalidCronError, build_trigger

FULL_ENV = {"BOT_TOKEN": "1:abc", "LLM_API_KEY": "k", "SEARCH_API_KEY": "s"}
ENV_NAMES = ("BOT_TOKEN", "LLM_API_KEY", "SEARCH_API_KEY", "DB_PATH", "TIMEZONE")


def test_missing_variables_are_all_listed() -> None:
    with pytest.raises(ConfigError) as exc:
        load_settings(env_file=None, db_path=None, dry_run=False, log_level="INFO", environ={})
    message = str(exc.value)
    assert "BOT_TOKEN" in message and "LLM_API_KEY" in message and "SEARCH_API_KEY" in message


def test_blank_variable_counts_as_missing() -> None:
    env = {**FULL_ENV, "BOT_TOKEN": "   "}
    with pytest.raises(ConfigError, match="BOT_TOKEN"):
        load_settings(env_file=None, db_path=None, dry_run=False, log_level="INFO", environ=env)


def test_env_file_is_read_and_environment_wins(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BOT_TOKEN=file\nLLM_API_KEY=file\nSEARCH_API_KEY=file\nTIMEZONE=Europe/Berlin\n"
    )
    settings = load_settings(
        env_file=env_file,
        db_path=None,
        dry_run=True,
        log_level="DEBUG",
        environ={"BOT_TOKEN": "env"},
    )
    assert settings.bot_token == "env"
    assert settings.llm_api_key == "file"
    assert settings.timezone == "Europe/Berlin"
    assert settings.dry_run is True


def test_cli_db_path_overrides_env_and_defaults_apply() -> None:
    settings = load_settings(
        env_file=None,
        db_path=Path("cli.db"),
        dry_run=False,
        log_level="INFO",
        environ={**FULL_ENV, "DB_PATH": "env.db"},
    )
    assert settings.db_path == Path("cli.db")
    assert settings.llm_model == "gpt-4o-mini"
    assert settings.timezone == "UTC"


def test_unknown_timezone_is_config_error() -> None:
    with pytest.raises(ConfigError, match="часовой пояс"):
        load_settings(
            env_file=None,
            db_path=None,
            dry_run=False,
            log_level="INFO",
            environ={**FULL_ENV, "TIMEZONE": "Mars/Base"},
        )


def test_missing_env_file_is_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="не найден"):
        load_settings(
            env_file=tmp_path / "nope.env",
            db_path=None,
            dry_run=False,
            log_level="INFO",
            environ=FULL_ENV,
        )


def test_parser_parses_flags() -> None:
    args = cli.build_parser().parse_args(
        ["--db-path", "x.db", "--env-file", "e.env", "--dry-run", "--log-level", "debug"]
    )
    assert args.db_path == Path("x.db")
    assert args.env_file == Path("e.env")
    assert args.dry_run is True
    assert args.log_level == "DEBUG"


def test_parser_rejects_bad_log_level() -> None:
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(["--log-level", "LOUD"])
    assert exc.value.code == 2


def test_main_prints_friendly_message_without_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("")
    assert cli.main(["--env-file", str(empty_env)]) == 2
    err = capsys.readouterr().err
    assert "Ошибка конфигурации" in err and "BOT_TOKEN" in err
    assert "Traceback" not in err


def test_main_reports_missing_env_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--env-file", str(tmp_path / "missing.env")]) == 2
    assert "не найден" in capsys.readouterr().err


def test_cron_validation() -> None:
    tz = zoneinfo.ZoneInfo("UTC")
    assert build_trigger("0 12 * * *", tz) is not None
    for bad in ("every day", "61 * * * *", "* * * *"):
        with pytest.raises(InvalidCronError):
            build_trigger(bad, tz)
