# Persistent settings in 0.4.0

Version 0.4.0 introduces integration-owned persistent state for user-configurable kettle settings.

The integration stores one state object per Home Assistant config entry using Home Assistant's `Store`. The stored state is intentionally centralized in the coordinator instead of being restored independently by every entity, because several entities expose the same underlying setting.

Persisted settings:

- Heat target
- Auto Keep Warm
- Keep Warm temperature
- Keep Warm time
- Lift Remember Temperature
- Boiling Reminder
- Keep Warm Reminder
- Do Not Disturb

The following remain device-driven and are never restored as stale state:

- water temperature
- kettle status / operation state
- fault
- warming time
- kettle lifting

The Heat target is special. Writing `target_temperature` to the kettle starts Heat, so a restored target is restored only inside the integration and is not written to the physical kettle during startup. It is sent to the kettle through the existing Heat command path when Heat is started.

Safe configuration properties are reconciled back to the kettle during startup. Until the kettle confirms a setting, the restored Home Assistant value remains authoritative and a stale polling response cannot replace it.

After confirmation, changes made outside Home Assistant can be adopted again and persisted, so the integration does not permanently fight the Mi Home app or local kettle controls.

On the first startup after installing 0.4.0, no previous persistent snapshot exists. The integration therefore adopts the current successful kettle read as the initial persistent baseline. This is expected: older releases did not maintain equivalent persistent storage.
