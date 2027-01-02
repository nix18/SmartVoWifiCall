import com.smartvowificall.ims.policy.CellularCoexistence;
import com.smartvowificall.ims.policy.CellularCoexistence.Mode;
import com.smartvowificall.ims.policy.FallbackPolicy;
import com.smartvowificall.ims.policy.FallbackPolicy.Egress;
import com.smartvowificall.ims.policy.RegistrationRouting;

/** Synthetic resolver only. No SIM access, radio commands, calls, SMS or network. */
public final class CellularCoexistenceTest {
  private static int checks;

  private static void check(boolean pass, String message) {
    checks++;
    if (!pass) throw new AssertionError(message);
  }

  private static final class Resolver implements RegistrationRouting.Backend {
    String current = "";
    int binds, restores;
    boolean fail;
    public String current() { return current; }
    public void selectIndependent() {
      if (fail) throw new IllegalStateException("BIND_FAILED");
      current = RegistrationRouting.OWN_PACKAGE;
      binds++;
    }
    public void restoreSystem() {
      if (fail) throw new IllegalStateException("RESTORE_FAILED");
      current = "";
      restores++;
    }
  }

  private static void modes() {
    check(CellularCoexistence.mode(null, "A", true) == Mode.EXCLUSIVE, "default is exclusive");
    check(CellularCoexistence.mode("", "A", true) == Mode.EXCLUSIVE, "orphaned grant ignored");
    check(CellularCoexistence.mode("A", "A", false) == Mode.PROBE, "fresh opt-in");
    check(CellularCoexistence.mode("A", "A", true) == Mode.PREFER_WIFI, "authorized");
    for (String key : new String[]{"B", "", null}) {
      Mode mode = CellularCoexistence.mode("A", key, true);
      check(mode == Mode.SIM_CHANGED && !CellularCoexistence.shared(mode), "do not inherit slot");
      check("COEXIST_SIM_CHANGED".equals(CellularCoexistence.blockReason(mode, false,
          Egress.AVAILABLE_TUN)), "no takeover of new SIM");
    }
    for (int flags = 0; flags < 64; flags++) {
      check(CellularCoexistence.canSwitch((flags & 1) != 0, (flags & 2) != 0, (flags & 4) != 0,
          (flags & 8) != 0, (flags & 16) != 0, (flags & 32) != 0) == (flags == 0),
          "only a disabled, idle, fully released slot may switch");
    }
    for (Mode mode : new Mode[]{Mode.PROBE, Mode.PREFER_WIFI}) {
      for (Egress egress : Egress.values()) {
        check((CellularCoexistence.blockReason(mode, false, egress) == null)
            == (egress == Egress.AVAILABLE_TUN), "must use live TUN");
        check("COEXIST_RELEASE_REQUIRED".equals(CellularCoexistence.blockReason(mode, true, egress)),
            "never adopt a lease");
      }
      check(FallbackPolicy.EGRESS_NOT_TUN.equals(CellularCoexistence.blockReason(mode, false,
          Egress.AVAILABLE_NOT_TUN)), "no direct cellular transport");
    }
    check(CellularCoexistence.blockReason(Mode.EXCLUSIVE, true, Egress.AVAILABLE_NOT_TUN) == null,
        "existing exclusive access unchanged");
    for (String tunnel : new String[]{"DISCONNECTED", "UNKNOWN", "", null}) {
      check(!CellularCoexistence.registered("REGISTERED", tunnel), "unknown tunnel rejected");
    }
    check(!CellularCoexistence.registered("CONNECTING", "CONNECTED"), "no SIP success");
    check(CellularCoexistence.registered("REGISTERED", "CONNECTED"), "both ready");
  }

  private static void routing() {
    for (boolean registered : new boolean[]{true,false}) {
      for (boolean grant : new boolean[]{true,false}) {
        for (boolean busy : new boolean[]{true,false}) {
          for (boolean owner : new boolean[]{true,false}) {
            Resolver r = new Resolver();
            if (owner) r.current = RegistrationRouting.OWN_PACKAGE;
            boolean target = registered && grant;
            try {
              RegistrationRouting.Result result = RegistrationRouting.synchronizeShared(
                  registered, grant, busy, r);
              check(result.independent == (busy ? owner : target), "provider selection");
              check(result.deferred == (busy && owner != target), "call deferral");
              check(r.binds == (!busy && !owner && target ? 1 : 0), "no pre-registration binds");
              check(r.restores == (!busy && owner && !target ? 1 : 0), "restore owned provider");
              RegistrationRouting.synchronizeShared(registered, grant, busy, r);
              check(r.binds + r.restores <= 1, "repeated sync is idempotent");
            } catch (Exception e) { throw new AssertionError(e); }
          }
        }
      }
    }
  }

  private static void faults() throws Exception {
    Resolver r = new Resolver();
    for (String other : new String[]{null, "other.ims"}) {
      r.current = other;
      try {
        RegistrationRouting.synchronizeShared(true, true, false, r);
        throw new AssertionError("unknown/third-party provider accepted");
      } catch (IllegalStateException e) {
        check(e.getMessage().equals(other == null ? "IMS_CONFIG_UNKNOWN" : "OTHER_CARRIER_OVERRIDE_PRESENT"),
            "wrong ownership failure");
      }
      check(r.binds + r.restores == 0, "unknown provider untouched");
    }
    r.current = "";
    r.fail = true;
    try {
      RegistrationRouting.synchronizeShared(true, true, false, r);
      throw new AssertionError("bind failure swallowed");
    } catch (IllegalStateException e) { check(r.current.isEmpty(), "failed bind"); }
    r.current = RegistrationRouting.OWN_PACKAGE;
    try {
      RegistrationRouting.synchronizeShared(false, true, false, r);
      throw new AssertionError("restore failure swallowed");
    } catch (IllegalStateException e) { check(r.restores == 0, "failed restore"); }
    r.fail = false;
    check(!RegistrationRouting.synchronizeShared(false,true,false,r).independent, "idle recovery");
  }

  public static void main(String[] args) throws Exception {
    modes();
    routing();
    faults();
    System.out.println("PASS " + checks + " cellular coexistence assertions");
  }
}
