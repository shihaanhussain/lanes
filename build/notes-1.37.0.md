# Lanes 1.37.0 · Private Windows build

## Connection check

- **Compare Ethernet and Wi-Fi** uses three IPv4 TCP connections per adapter and verifies the server certificate for www.microsoft.com. It also checks which adapter Windows uses without forcing a route. The timing is median TCP connection time. It excludes TLS handshake time and does not measure game latency or download speed. A failure may be specific to that site.
- **Watch for 90 seconds** follows Windows routing. It checks the same site about every four seconds and records adapter changes, failed checks and the first successful check after a failure. The time between samples is an estimate of recovery time. Stop cancels future samples. The history stays in the panel until the next run or app exit.
- **Check Wi-Fi and Ethernet failover** reports the gateway states and combined route costs when both adapters qualify. A stale neighbor entry alone does not trigger repair. The elevated repair checks Windows route selection and the specific alternate adapter's gateway. An unbound ping to a gateway shared by both adapters cannot identify which one answered.

Use comparison only on trusted networks without a VPN. The tests are opt-in and make no connection changes. A repair has separate confirmation and can interrupt active connections.

## Verification

97 of 97 packaged checks and all 26 source suites passed. The network tests cover a changing route, ambiguous source addresses, connection failure, successful priority change and rollback using simulated route commands. A separate JavaScript test covered Ethernet loss, recovery over Wi-Fi, return to Ethernet, timeout and stopping during an outstanding request.

An isolated upgrade from 1.36.0, shortcut verification, forced rollback and registry cleanup passed. Elevated helper removal and delayed deletion were simulated. The existing installation was left untouched. The installer remains unsigned.

## Still open for 2.0

A live outage and route repair have not been exercised. Pending work includes firmware fan curves, charging and GPU switching, mouse memory writes and hardware mapping, system-wide audio processing, physical Bluetooth reconnect, protected-game testing, additional GPU optimization, service cleanup, provider testing and clean-machine verification.

## Live network results

The new comparison verified 3/3 connections on each adapter. Ethernet had a 14.3 ms median TCP connection time and Wi-Fi had 21.7 ms. Windows selected Ethernet for all 23 checks during the 90-second backend run. Route priorities and adapter identities matched before and after. The final Wi-Fi neighbor entry was stale. No repair was indicated.

