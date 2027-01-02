package com.smartvowificall.ims.policy;

/** Per-slot opt-in is scoped to a specific SIM, never a permission for a replacement profile. */
public final class CellularCoexistence {
  public enum Mode { EXCLUSIVE, PROBE, PREFER_WIFI, SIM_CHANGED }

  private CellularCoexistence() {}

  /** An old slot_billable value is deliberately not an input to this decision. */
  public static Mode mode(String optedInKey, String liveKey, boolean allowCalls) {
    if (optedInKey == null || optedInKey.isEmpty()) return Mode.EXCLUSIVE;
    if (!optedInKey.equals(liveKey)) return Mode.SIM_CHANGED;
    return allowCalls ? Mode.PREFER_WIFI : Mode.PROBE;
  }

  public static boolean shared(Mode mode) {
    return mode == Mode.PROBE || mode == Mode.PREFER_WIFI;
  }

  /** Switching the policy must never implicitly power up a modem held by the old policy. */
  public static boolean canSwitch(boolean slotEnabled, boolean busy, boolean hasBinding,
      boolean hasJournal, boolean radioHeld, boolean providerOwned) {
    return !slotEnabled && !busy && !hasBinding && !hasJournal && !radioHeld && !providerOwned;
  }

  /** A shared slot uses an explicit live TUN, not a direct or system route. */
  public static String blockReason(Mode mode, boolean radioHeld, FallbackPolicy.Egress egress) {
    if (mode == Mode.EXCLUSIVE) return null;
    if (mode == Mode.SIM_CHANGED) return "COEXIST_SIM_CHANGED";
    if (radioHeld) return "COEXIST_RELEASE_REQUIRED";
    if (egress == FallbackPolicy.Egress.AVAILABLE_NOT_TUN) return FallbackPolicy.EGRESS_NOT_TUN;
    if (egress != FallbackPolicy.Egress.AVAILABLE_TUN) return FallbackPolicy.EGRESS_UNAVAILABLE;
    return null;
  }

  /** Unknown tunnel state is not sufficient evidence to take over Android telephony. */
  public static boolean registered(String ims, String tunnel) {
    return "REGISTERED".equals(ims) && "CONNECTED".equals(tunnel);
  }
}
