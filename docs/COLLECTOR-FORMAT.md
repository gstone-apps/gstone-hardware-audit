# Collector file format

gStone Hardware Audit can import hardware lists gathered by a collector on another computer. Linux is the first collector. Windows and macOS collectors can use the same file format later.

## File name

The collector saves one JSON file per computer:

`<machine-name>.json`

The machine name is the hostname, cleaned so it is safe as a file name. The default folder is `scans/` next to the collector.

## Required fields

| Field | Meaning |
| --- | --- |
| `format` | `gstone-hardware-audit-collector`. Older files with `gstone-insurance-audit-collector` still import. |
| `format_version` | Integer. This program reads version `1`. |
| `collector_platform` | `linux` for the current collector. Later collectors may use `windows` or `macos`. |
| `collector_version` | Version of the collector program that wrote the file. |
| `collected_at` | Collection time in ISO 8601, for example `2026-12-29T09:30:00+00:00`. |
| `hostname` | Computer name. |
| `items` | Hardware rows in the same shape as a local scan. |

Unknown fields are ignored. A file that is not this format, or that is damaged, is rejected with a plain-English message.

## Hardware rows

Each entry in `items` is one machine or device:

- the parent computer (`category`: `PC / Laptop`)
- child or related items: monitors, drives, network adapters, USB devices, Bluetooth devices, keyboards, mice, and internal parts

Useful row fields:

- `machine` — hostname
- `category` — `PC / Laptop`, `Monitor`, `Drive`, `Network`, `USB Device`, `Bluetooth Device`, or `Keyboard / Mouse`
- `make`, `model`, `serial`, `details`
- `placement` — `primary` or `internal`
- `parent_id` — parent computer id for internal parts
- `tran` — drive connection such as `NVMe`, `SATA`, or `USB`
- `last_seen`, `last_scanned`

The importer uses the same duplicate-matching rules as a re-scan. Collecting the same computer again updates the existing rows. Room, Purchase Date, Value, Currency, and Notes already entered in the main list are kept.

Imported rows are marked with source `Collector`. Last Scanned is taken from `collected_at`.

## Example

```json
{
  "format": "gstone-hardware-audit-collector",
  "format_version": 1,
  "collector_platform": "linux",
        "collector_version": "1.3",
  "collected_at": "2026-12-29T09:30:00+00:00",
  "hostname": "workshop-pc",
  "items": [
    {
      "machine": "workshop-pc",
      "category": "PC / Laptop",
      "make": "Example",
      "model": "Desk PC",
      "serial": "PC123",
      "details": "Example CPU · 16 GB · workshop-pc",
      "placement": "primary"
    }
  ]
}
```
