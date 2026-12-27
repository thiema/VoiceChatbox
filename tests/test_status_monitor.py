from src import status_monitor as status


class FakeOled:
    device = object()

    def __init__(self):
        self.calls = []

    def show_status(self, title, detail):
        self.calls.append((title, detail))


def test_report_writes_log_and_oled(tmp_path, capsys):
    oled = FakeOled()
    log = tmp_path / "status.log"
    status.configure(oled=oled, log_path=str(log))
    status.report("bereit", "OK GOOGLE erkannt")
    status.show_text("wie spät ist es")
    status.show_text("wie spät ist es")  # unchanged → no redraw

    assert "BEREIT" in capsys.readouterr().out
    assert "BEREIT     OK GOOGLE erkannt" in log.read_text(encoding="utf-8")
    assert oled.calls == [("BEREIT", "OK GOOGLE erkannt"), ("BEREIT", "wie spät ist es")]
    status.configure(oled=None, log_path="")


def test_works_without_oled_and_log(capsys):
    status.configure(oled=None, log_path="")
    status.report("fehler", "Mikrofon weg")
    assert "FEHLER" in capsys.readouterr().out
