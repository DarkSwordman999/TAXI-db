"""Capture the actual TAXI Tkinter GUI on an already loaded real-data database."""
import argparse
import os
import sys
import time
from pathlib import Path
import tkinter as tk

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from gui import TaxiApp  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "demo")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    app = TaxiApp(root)
    root.geometry("1580x900+25+12")
    root.update()
    if not app.conn:
        raise RuntimeError("No database connection")
    frames, durations = [], []

    def capture(ms, filename=None):
        root.update_idletasks()
        root.update()
        time.sleep(0.15)
        x, y = root.winfo_rootx(), root.winfo_rooty()
        opts = {"xdisplay": os.environ.get("DISPLAY")} if sys.platform.startswith("linux") else {}
        frame = ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()), **opts).convert("RGB")
        if filename:
            frame.save(args.output / filename, optimize=True)
        frames.append(frame)
        durations.append(ms)

    try:
        capture(2400, "dashboard.png")
        app.limit_var.set("30")
        app.filter_field_var.set("таксопарк")
        app.filter_value_var.set("Flash")
        app.latest_rides()
        assert app.last_rows, "No filtered rides"
        capture(2600, "filtered-rides.png")
        app.company_stats()
        assert app.last_rows
        capture(2200, "company-stats.png")
        app.chart_monthly_revenue()
        root.update()
        charts = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        assert charts
        charts[-1].geometry("850x540+300+160")
        charts[-1].lift()
        capture(2800, "monthly-chart.png")
        charts[-1].destroy()
        app.dashboard()
        capture(1600)
        frames[0].save(args.output / "taxi-workflow.gif", save_all=True, append_images=frames[1:],
                       duration=durations, loop=0, optimize=True, disposal=2)
    finally:
        if app.conn:
            app.conn.close()
        root.destroy()


if __name__ == "__main__":
    main()
