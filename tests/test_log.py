"""Tests for log.py: tagged console output, timestamped file output, verbose flag."""

from pi_standardize.log import REPORT, setup_logging


def test_file_gets_every_level_with_timestamp_and_tag(tmp_path):
    log_file = tmp_path / "logs" / "run.log"
    log = setup_logging(verbose=False, log_path=log_file)
    log.debug("detail line")
    log.log(REPORT, "summary line")
    text = log_file.read_text()
    assert "[DEBUG] detail line" in text
    assert "[REPORT] summary line" in text
    assert text[:4].isdigit()


def test_console_hides_detail_unless_verbose(tmp_path, capsys):
    log = setup_logging(verbose=False, log_path=tmp_path / "a.log")
    log.info("hidden detail")
    log.log(REPORT, "shown summary")
    log.warning("shown warning")
    err = capsys.readouterr().err
    assert "hidden detail" not in err
    assert "[REPORT] shown summary" in err
    assert "[WARN] shown warning" in err

    log = setup_logging(verbose=True, log_path=tmp_path / "b.log")
    log.info("visible detail")
    assert "[INFO] visible detail" in capsys.readouterr().err
