pragma Singleton
import QtQuick

// Gemeinsames Protokoll der Attrappen: jede Zeile geht als „qssim {json}“ an tests/qs_sim.py
QtObject {
    function log(kind, data) { console.info("qssim " + JSON.stringify({ kind: kind, data: data })) }
}
