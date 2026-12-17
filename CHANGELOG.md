# Changelog

## 0.4.0 (2026-12-17)
### Features
* persist Home Assistant-owned kettle settings across Home Assistant restarts
* restore Heat target, Keep-warm state and temperature, Keep-warm time, and configuration switches from persistent storage
* reconcile safely writable kettle settings with the restored Home Assistant state on startup
* keep the restored Heat target authoritative until the physical kettle confirms it, without writing the target property in a way that could start heating

### Design
* on the first run after upgrading to 0.4.0, the current kettle settings become the persistent baseline because older versions did not persist them
* use a single coordinator-owned persistent state instead of `RestoreEntity` on each duplicate entity
* keep live physical state such as water temperature, status, fault and kettle lifting device-driven
* never restore the main kettle's active heating/boiling state after restart
