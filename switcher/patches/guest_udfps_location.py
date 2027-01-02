"""The in-display fingerprint sensor's place for the guest, from the phone (0.5.18).

Samsung's fingerprint HAL gives a guest framework no sensor location, so the guest's SystemUI kept the sensor at
0,0 with no size (Nothing OS on the owner's A36: "fingerprintSensorLocation=Point(0, 0)", udfpsBounds empty,
shouldListenForUdfps=false): it never drew the sensor or sent the HAL its finger-down events, and touches were
acquired but never matched. FingerprintProvider.getWorkaroundSensorProps, which the AIDL provider asks before the HAL's
props (an image's own sfps resource answer wins over the HAL there), first asks OneOSUdfps.props(): the location
guest_prepare.sh wrote to /data/system/oneos_udfps from the phone's own sysfs, or null, and the method goes on as
before.

Adds OneOSUdfps.smali (scripts/build-udfps-smali.sh) next to FingerprintProvider and the hook at the method's entry.
A jar that already has the hook is left as it is.

Newer frameworks (Motorola Hello UI 17, Android 17) take the workaround list in Sensor.getFingerprintSensorPropertiesInternal
only for a side-key sensor (isAnySidefpsType), so the A36's in-display sensor still got the HAL's empty place (12-20: no
circle, lock screen pushed down, enrolment crashed; dumpsys fingerprint "x: 0, y: 0, r: 0"). There the check is made
true; a non-empty list is still the condition, and only OneOSUdfps or an image's own resource fills it.

Usage: guest_udfps_location.py <smali root dir>
Prints the smali_* directory it changed.
"""
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REL = os.path.join("com", "android", "server", "biometrics", "sensors", "fingerprint", "aidl", "FingerprintProvider.smali")
HELPER = "Lcom/android/server/biometrics/sensors/fingerprint/aidl/OneOSUdfps;"
SENSOR_REL = os.path.join("com", "android", "server", "biometrics", "sensors", "fingerprint", "aidl", "Sensor.smali")
SIDEFPS = "Landroid/hardware/fingerprint/FingerprintSensorPropertiesInternal;->isAnySidefpsType()Z"
SENSOR_MARK = "# OneOS: the workaround place for any sensor type"
HEAD = re.compile(r"^\.method (?:[a-z]+ )*getWorkaroundSensorProps\(Landroid/content/Context;\)Ljava/util/List;$")


TYPE_MARK = "# OneOS: the guest's UDFPS sensor type from oneos_udfps_type"

def patch_sensor(root):
    """Sensor.getFingerprintSensorPropertiesInternal: workaround list for any sensor type, and override
    sensorType when OneOSUdfps.type() says the hardware is UDFPS. Returns the smali dir or None."""
    hits = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if os.path.join(d, f).endswith(os.sep + SENSOR_REL)]
    if len(hits) != 1:
        return None
    path = hits[0]
    lines = open(path).read().split("\n")
    starts = [i for i, l in enumerate(lines) if l.startswith(".method ") and " getFingerprintSensorPropertiesInternal(" in l]
    if len(starts) != 1:
        return None
    a = starts[0]
    b = next(i for i in range(a, len(lines)) if lines[i] == ".end method")
    changed = False
    if not any(SENSOR_MARK in l for l in lines[a:b]):
        calls = [i for i in range(a, b) if SIDEFPS in lines[i]]
        if calls:
            if len(calls) != 1 or not any("Ljava/util/List;->isEmpty()Z" in lines[i] for i in range(a, calls[0])):
                sys.exit(f"{path}: getFingerprintSensorPropertiesInternal: unexpected isAnySidefpsType use ({len(calls)})")
            c = calls[0]
            k = next(i for i in range(c + 1, b) if lines[i].strip())
            m = re.fullmatch(r"\s*move-result (v\d+|p\d+)", lines[k])
            if not m or not re.fullmatch(r"v(\d|1[0-5])", m.group(1)):
                sys.exit(f"{path}: getFingerprintSensorPropertiesInternal: unexpected isAnySidefpsType result")
            lines[c] = "    " + SENSOR_MARK + " (the phone's in-display sensor too)"
            lines[k] = f"    const/4 {m.group(1)}, 0x1"
            changed = True
            print("Sensor.getFingerprintSensorPropertiesInternal: the workaround place for any sensor type, not only side-key", file=sys.stderr)
        else:
            # AIDL (Android 14+): no sidefps gate; the workaround list is used when non-empty. Just mark as seen.
            lines[a+1:a+1] = ["    " + SENSOR_MARK + " (AIDL: workaround list used when non-empty)"]
            b += 1
            changed = True

    # Detect the type hook by code, not by the comment: apktool drops comments and renames labels
    # (:oneos_udfps_type_done becomes :cond_N) when an already-built jar is decoded.
    calls = [i for i in range(a, b) if f"invoke-static {{}}, {HELPER}->type()I" in lines[i]]
    has_type = len(calls) == 1
    if has_type:
        # Repair jars built before the branch condition was corrected: if-lez kept the HAL's
        # rear sensorType whenever OneOSUdfps.type() returned a valid UDFPS type (> 0).
        c = calls[0]
        for i in range(c + 1, min(c + 6, b)):
            m = re.fullmatch(r"\s*if-lez ([vp]\d+), (:\w+)", lines[i])
            if m:
                lines[i] = f"    if-gtz {m.group(1)}, {m.group(2)}"
                changed = True
                print("Sensor.getFingerprintSensorPropertiesInternal: fixed inverted OneOSUdfps.type() branch", file=sys.stderr)
                break
    else:
        igets = [i for i in range(a, b) if re.search(r"iget-byte [vp]\d+, [vp]\d+, Landroid/hardware/biometrics/fingerprint/SensorProps;->sensorType:B", lines[i])]
        if len(igets) == 1:
            idx = igets[0]
            m = re.search(r"iget-byte (v\d+|p\d+), ([vp]\d+), Landroid/hardware/biometrics/fingerprint/SensorProps;->sensorType:B", lines[idx])
            reg = m.group(1)
            if re.fullmatch(r"v(\d|1[0-5])", reg):
                block = [
                    "    " + TYPE_MARK,
                    f"    invoke-static {{}}, {HELPER}->type()I",
                    f"    move-result {reg}",
                    f"    if-gtz {reg}, :oneos_udfps_type_done",
                    "    " + lines[idx].strip(),
                    "    :oneos_udfps_type_done",
                ]
                lines[idx+1:idx+1] = block
                b += len(block)
                changed = True
                print("Sensor.getFingerprintSensorPropertiesInternal: sensorType overridden by OneOSUdfps.type() when present", file=sys.stderr)
            else:
                print("guest_udfps_location: sensorType register not v0-v15, skip type override", file=sys.stderr)
        elif igets:
            print("guest_udfps_location: unexpected sensorType iget count, skip type override", file=sys.stderr)
        else:
            print("guest_udfps_location: no SensorProps.sensorType iget found, skip type override", file=sys.stderr)

    if changed:
        open(path, "w", encoding="utf-8").write("\n".join(lines))
        return os.path.relpath(path, root).split(os.sep)[0]
    if has_type:
        return os.path.relpath(path, root).split(os.sep)[0]
    return None


def ensure_helper(root, near_path=None):
    src = os.path.join(HERE, "OneOSUdfps.smali")
    pkg = os.path.dirname(REL)
    helpers = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f == "OneOSUdfps.smali" and os.path.join(d, f).endswith(os.sep + os.path.join(pkg, "OneOSUdfps.smali"))]
    if len(helpers) > 1:
        sys.exit(f"guest_udfps_location: {len(helpers)} copies of OneOSUdfps.smali")
    if helpers:
        dst = helpers[0]
    elif near_path:
        dst = os.path.join(os.path.dirname(near_path), "OneOSUdfps.smali")
    else:
        prov = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if os.path.join(d, f).endswith(os.sep + REL)]
        if len(prov) != 1:
            sys.exit("guest_udfps_location: no OneOSUdfps and no single FingerprintProvider to put it next to")
        dst = os.path.join(os.path.dirname(prov[0]), "OneOSUdfps.smali")
    import filecmp
    if not (os.path.exists(dst) and filecmp.cmp(src, dst, shallow=False)):
        shutil.copyfile(src, dst)
        return os.path.relpath(dst, root).split(os.sep)[0]
    return None


def main(root):
    changed = []
    sensor_dir = patch_sensor(root)
    if sensor_dir:
        changed.append(sensor_dir)
    hits = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if os.path.join(d, f).endswith(os.sep + REL)]
    if len(hits) != 1:
        sys.exit(f"expected one {REL}, found {len(hits)}")
    path = hits[0]
    lines = open(path).read().split("\n")
    if any(HELPER in l for l in lines):
        print("guest_udfps_location: already in this jar", file=sys.stderr)
        d = ensure_helper(root, path)
        if d:
            print("guest_udfps_location: updated OneOSUdfps.smali", file=sys.stderr)
            changed.append(d)
        for d in sorted(set(changed)):
            print(d)
        return
    heads = [i for i, l in enumerate(lines) if HEAD.match(l)]
    if len(heads) != 1:
        sys.exit(f"{path}: getWorkaroundSensorProps(Context) found {len(heads)} times, expected once")
    i = heads[0]
    m = re.fullmatch(r"\s*\.locals (\d+)", lines[i + 1])
    if not m or int(m.group(1)) < 1:
        sys.exit(f"{path}: unexpected getWorkaroundSensorProps header")
    j = i + 2
    while True:
        s = lines[j].strip()
        if s.startswith(".param") or s in ("", ".end param"):
            j += 1
        elif s.startswith(".annotation"):
            while lines[j].strip() != ".end annotation":
                j += 1
            j += 1
        else:
            break
    lines[j:j] = [
        "    # OneOS: the phone's own sensor place (Samsung's HAL gives the guest none); null: the image's answer.",
        f"    invoke-static {{}}, {HELPER}->props()Ljava/util/List;",
        "",
        "    move-result-object v0",
        "",
        "    if-eqz v0, :oneos_udfps_image",
        "",
        "    return-object v0",
        "",
        "    :oneos_udfps_image",
    ]
    open(path, "w").write("\n".join(lines))
    d = ensure_helper(root, path)
    if d:
        changed.append(d)
    changed.append(os.path.relpath(path, root).split(os.sep)[0])
    print("FingerprintProvider.getWorkaroundSensorProps: the phone's sensor place first (OneOSUdfps)", file=sys.stderr)
    for d in sorted(set(changed)):
        print(d)


if __name__ == "__main__":
    main(sys.argv[1])
