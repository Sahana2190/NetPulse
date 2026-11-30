import { apiDelete, apiGet, apiPost } from "./client";

export type DeviceType = "router" | "switch" | "server";
export type DeviceStatus = "online" | "offline";

export interface Device {
  device_id: string;
  name: string;
  device_type: DeviceType;
  ip_address: string;
  status: DeviceStatus;
  location?: string | null;
}

export interface DeviceCreate {
  name: string;
  device_type: DeviceType;
  ip_address: string;
  status?: DeviceStatus;
  location?: string | null;
}

export function listDevices(): Promise<Device[]> {
  return apiGet<Device[]>("/devices");
}

export function createDevice(device: DeviceCreate): Promise<Device> {
  return apiPost<Device>("/devices", device);
}

export function deleteDevice(deviceId: string): Promise<void> {
  return apiDelete(`/devices/${encodeURIComponent(deviceId)}`);
}
