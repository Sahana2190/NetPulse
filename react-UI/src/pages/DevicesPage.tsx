import { type FormEvent, useEffect, useState } from "react";
import {
  createDevice,
  deleteDevice,
  listDevices,
  type Device,
  type DeviceCreate,
  type DeviceType,
} from "../api/devices";

const ipv4Pattern =
  /^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$/;

const emptyForm: DeviceCreate = {
  name: "",
  device_type: "router",
  ip_address: "",
  status: "online",
};

function isDeviceType(value: string): value is DeviceType {
  return value === "router" || value === "switch" || value === "server";
}

function isDeviceStatus(
  value: string,
): value is NonNullable<DeviceCreate["status"]> {
  return value === "online" || value === "offline";
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "An unexpected error occurred.";
}

export default function DevicesPage() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [form, setForm] = useState<DeviceCreate>(emptyForm);
  const [loading, setLoading] = useState(true);
  const [reloadCount, setReloadCount] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [deletingDeviceId, setDeletingDeviceId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    listDevices()
      .then((loadedDevices) => {
        if (active) setDevices(loadedDevices);
      })
      .catch((loadError: unknown) => {
        if (active) {
          setLoadError(getErrorMessage(loadError));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [reloadCount]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = form.name.trim();
    const ipAddress = form.ip_address.trim();
    if (!name) {
      setValidationError("Enter a device name.");
      return;
    }
    if (!ipv4Pattern.test(ipAddress)) {
      setValidationError("Enter a valid IPv4 address, such as 192.0.2.10.");
      return;
    }

    setSubmitting(true);
    setError(null);
    setValidationError(null);
    setSuccess(null);
    try {
      const createdDevice = await createDevice({
        ...form,
        name,
        ip_address: ipAddress,
        location: form.location?.trim() || null,
      });
      setDevices((currentDevices) => [...currentDevices, createdDevice]);
      setForm(emptyForm);
      setSuccess(`${createdDevice.name} was added.`);
    } catch (submitError: unknown) {
      setError(getErrorMessage(submitError));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(deviceId: string) {
    setDeletingDeviceId(deviceId);
    setError(null);
    setSuccess(null);
    try {
      await deleteDevice(deviceId);
      setDevices((currentDevices) =>
        currentDevices.filter((device) => device.device_id !== deviceId),
      );
      setSuccess("Device deleted.");
    } catch (deleteError: unknown) {
      setError(getErrorMessage(deleteError));
    } finally {
      setDeletingDeviceId(null);
    }
  }

  return (
    <main className="page">
      <div className="page-heading">
        <p className="eyebrow">INVENTORY</p>
        <h1>Devices</h1>
        <p className="page-description">
          Register network equipment and keep its status in one place.
        </p>
      </div>

      <div className="device-layout">
        <section className="panel" aria-labelledby="create-device-heading">
          <div className="panel-heading">
            <div>
              <h2 id="create-device-heading">Add a device</h2>
              <p>Enter the device details to add it to your inventory.</p>
            </div>
          </div>
          <form className="device-form" onSubmit={handleSubmit} noValidate>
            {validationError && (
              <p className="inline-error" id="device-form-error" role="alert">
                {validationError}
              </p>
            )}
            {error && (
              <p className="inline-error" role="alert">
                {error}
              </p>
            )}
            {success && (
              <p className="inline-success" role="status">
                {success}
              </p>
            )}
          <label className="field">
            Name
            <input
              required
              maxLength={100}
              aria-invalid={Boolean(validationError)}
              aria-describedby={validationError ? "device-form-error" : undefined}
              value={form.name}
              onChange={(event) =>
                setForm({ ...form, name: event.currentTarget.value })
              }
            />
          </label>

          <label className="field">
            Type
            <select
              value={form.device_type}
              onChange={(event) => {
                const value = event.currentTarget.value;
                if (isDeviceType(value)) {
                  setForm({ ...form, device_type: value });
                }
              }}
            >
              <option value="router">Router</option>
              <option value="switch">Switch</option>
              <option value="server">Server</option>
            </select>
          </label>

          <label className="field">
            IPv4 address
            <input
              required
              type="text"
              inputMode="decimal"
              placeholder="192.0.2.10"
              aria-invalid={Boolean(validationError)}
              aria-describedby={validationError ? "device-form-error" : undefined}
              value={form.ip_address}
              onChange={(event) =>
                setForm({ ...form, ip_address: event.currentTarget.value })
              }
            />
          </label>

          <label className="field">
            Location
            <input
              maxLength={100}
              value={form.location ?? ""}
              onChange={(event) =>
                setForm({ ...form, location: event.currentTarget.value })
              }
            />
          </label>

          <label className="field">
            Status
            <select
              value={form.status ?? "online"}
              onChange={(event) => {
                const value = event.currentTarget.value;
                if (isDeviceStatus(value)) {
                  setForm({ ...form, status: value });
                }
              }}
            >
              <option value="online">Online</option>
              <option value="offline">Offline</option>
            </select>
          </label>

          <button
            className="button button--primary"
            type="submit"
            disabled={submitting}
          >
            {submitting ? "Adding device…" : "Add device"}
          </button>
        </form>
        </section>

        <section className="panel" aria-labelledby="device-list-heading">
          <div className="panel-heading">
            <div>
              <h2 id="device-list-heading">Device list</h2>
              <p>{devices.length} registered</p>
            </div>
            {loadError && (
              <button
                className="button button--secondary"
                type="button"
                onClick={() => {
                  setLoading(true);
                  setLoadError(null);
                  setReloadCount((count) => count + 1);
                }}
              >
                Retry
              </button>
            )}
          </div>
          {loadError ? (
            <p className="inline-error" role="alert">
              Could not load devices: {loadError}
            </p>
          ) : loading ? (
            <p className="loading-state" role="status">
              Loading devices…
            </p>
          ) : devices.length === 0 ? (
            <div className="empty-state">
              <h3>No devices yet</h3>
              <p>Add your first device using the form.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="device-table">
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Type</th>
                    <th scope="col">IP address</th>
                    <th scope="col">Status</th>
                    <th scope="col">Location</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {devices.map((device) => (
                    <tr key={device.device_id}>
                      <td className="device-name">{device.name}</td>
                      <td>{device.device_type}</td>
                      <td>{device.ip_address}</td>
                      <td>
                        <span
                          className={`status-pill status-pill--${device.status}`}
                        >
                          {device.status}
                        </span>
                      </td>
                      <td>{device.location || "—"}</td>
                      <td>
                        <button
                          className="button button--danger"
                          type="button"
                          disabled={deletingDeviceId !== null}
                          onClick={() => handleDelete(device.device_id)}
                        >
                          {deletingDeviceId === device.device_id
                            ? "Deleting…"
                            : "Delete"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
