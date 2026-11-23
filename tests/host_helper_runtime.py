"""Functional probe for the host helper, run on both sides of the bus.

Native (must be refused):
    python3 tests/host_helper_runtime.py

Inside the Juno Flatpak (must return live data; mount this script):
    flatpak run --talk-name=io.github.kikaraage.JunoHost1 \
        --filesystem="$(pwd):ro" --command=python3 io.github.kikaraage.Juno \
        "$(pwd)/tests/host_helper_runtime.py"
"""
import json

from gi.repository import Gio, GLib

BUS = "io.github.kikaraage.JunoHost1"
OBJECT = "/io/github/kikaraage/JunoHost1"


def main() -> None:
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    try:
        value = bus.call_sync(
            BUS, OBJECT, BUS, "Collect", None,
            GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE, 30000, None)
    except GLib.Error as error:
        print("ERROR", Gio.DBusError.get_remote_error(error) or str(error))
        return
    data = json.loads(value.unpack()[0])
    print("OK mode=%s sources=%d logs=%d units=%d resources=%d" % (
        data["mode"], len(data["sources"]), len(data["logs"]),
        len(data["units"]), len(data["resources"])))


if __name__ == "__main__":
    main()
