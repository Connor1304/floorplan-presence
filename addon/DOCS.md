# Floorplan Presence

Opens in the sidebar as **Floorplan**. Draw your rooms, add your LD2450 sensors
(pick each one's Home Assistant device), then draw zones. Each zone appears in
Home Assistant as `binary_sensor.<zone name>_zone` through MQTT.

## Options

- **simulate**: use pretend people instead of real sensors.
- **mqtt_host / port / user / password**: your MQTT broker. The defaults suit the
  Mosquitto add-on; set a user and password if your broker needs a login.
