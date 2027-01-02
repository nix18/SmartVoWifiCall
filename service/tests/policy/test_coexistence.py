"""Run the production Android-side radio gates with offline substitutes, never a live SIM."""
from pathlib import Path
import os
import subprocess
import tempfile

APP = Path(__file__).resolve().parents[2] / 'app/src/main/java/com/smartvowificall/ims'
identity = (APP / 'root/RootIdentityMain.java').read_text(encoding='utf-8')
controller = (APP / 'RuntimeController.java').read_text(encoding='utf-8')
supervisor = (APP / 'RootSupervisor.java').read_text(encoding='utf-8')


def section(text, start, stop):
    """Extract a complete method or a contiguous set of production methods."""
    first = text.index(start)
    return text[first:text.index(stop, first)]


radio = section(identity, '  private static void requireCoexistRadio(',
                '  /** Recheck the root-owned candidate')
send_gate = section(controller, '  void verifySendRoute(', '  void setEnabled(')
harness = r'''
import java.util.*;
public class CoexistAdapterTest {
  static class Identity {int subId=21, slotId=1;}
  static class JSONObject {
    Map<String,Object> v=new HashMap<>();
    boolean has(String k){return v.containsKey(k);}
    Object opt(String k){return v.get(k);}
  }
  static class Failure extends Exception {Failure(String code){super(code);}}
  static class ExclusiveRadio {static final int ON=1;}
  static class ClashConfig {static boolean isBuiltinTun(String name){return name.equals("wfctun0");}}
  static class TunEgress {static void requireDevice(String n)throws Failure{
    if(!n.equals("tun0"))throw new Failure("TUN_REQUIRED");}}
  static class Lease {boolean exists(){return lease;}}
  static boolean lease;
  static int state=1,exclusiveChecks;
  static int radioState(Identity s)throws Failure{
    if(state<0)throw new Failure("RADIO_STATE_UNKNOWN");return state;
  }
  static Lease radioJournal(int s){return new Lease();}
  static void requireRadioOff(Identity s)throws Failure{
    exclusiveChecks++; if(!lease||state!=0)throw new Failure("CELLULAR_RADIO_NOT_OFF");
  }
  static class Binding {
    boolean coexist=true, provider=true;
    Identity sim=new Identity();
    boolean providerAllowed(){return provider;}
    int slot(){return sim.slotId;}
  }
  static class Root {
    int exclusive,shared;
    void verifyRadioOff(Identity sim){exclusive++;}
    void verifyCoexist(Identity sim){shared++;}
  }
  final Root root=new Root();
  final Map<Integer,Binding> bindings=new HashMap<>();
  boolean master=true, active=true, ready=true;
  boolean enabled(){return master;}
  boolean slotEnabled(int slot){return active;}
  boolean radioReady(Binding b){return ready;}
''' + radio + send_gate + r'''
  interface Task {void run()throws Exception;}
  static void rejects(String reason,Task action)throws Exception {
    try {action.run();throw new AssertionError("accepted: "+reason);}
    catch(Exception error){if(!reason.equals(error.getMessage()))throw error;}
  }
  public static void main(String[] args)throws Exception {
    Identity sim=new Identity();JSONObject cfg=new JSONObject();
    rejects("CELLULAR_RADIO_NOT_OFF",()->requireConfigRadio(sim,cfg,"wfctun0"));
    lease=true;state=0;requireConfigRadio(sim,cfg,"wfctun0");
    cfg.v.put("coexistSubId",21);
    rejects("COEXIST_RELEASE_REQUIRED",()->requireConfigRadio(sim,cfg,"wfctun0"));
    lease=false;
    rejects("COEXIST_MODEM_OFF",()->requireConfigRadio(sim,cfg,"wfctun0"));
    state=-1;
    rejects("RADIO_STATE_UNKNOWN",()->requireConfigRadio(sim,cfg,"wfctun0"));
    state=1;
    requireConfigRadio(sim,cfg,"wfctun0"); requireConfigRadio(sim,cfg,"tun0");
    for(String iface:new String[]{"rmnet_data0","@system","wlan0"})
      rejects("TUN_REQUIRED",()->requireConfigRadio(sim,cfg,iface));
    for(Object key:new Object[]{"21",null,20,true}){
      cfg.v.put("coexistSubId",key);
      rejects("SUBSCRIPTION_CHANGED",()->requireConfigRadio(sim,cfg,"wfctun0"));
    }
    if(exclusiveChecks!=2)throw new AssertionError("exclusive state conflated with shared");
    CoexistAdapterTest a=new CoexistAdapterTest();Binding b=new Binding();
    rejects("IMS_NOT_READY",()->a.verifySendRoute(b));
    a.bindings.put(1,b);
    a.master=false; rejects("IMS_NOT_READY",()->a.verifySendRoute(b)); a.master=true;
    a.active=false; rejects("IMS_NOT_READY",()->a.verifySendRoute(b)); a.active=true;
    a.ready=false; rejects("IMS_NOT_READY",()->a.verifySendRoute(b)); a.ready=true;
    b.provider=false; rejects("IMS_NOT_READY",()->a.verifySendRoute(b)); b.provider=true;
    a.verifySendRoute(b); b.coexist=false; a.verifySendRoute(b);
    if(a.root.shared!=1||a.root.exclusive!=1)throw new AssertionError("wrong pre-send route");
    System.out.println("PASS real config and pre-send gates: disabled, busy leases, stale SIM, TUN, modem and route separation");
  }
}
'''

# Fail if a future refactor puts exclusive control before the shared branch or
# accidentally lets the shared path publish synthetic cellular service.
loop = section(controller, '          fallbackReleasedSlots.remove(slotId);\n          // A shared SIM',
               '        if (!releaseSlots.isEmpty()')
assert loop.index('!= Mode.EXCLUSIVE) continue;') < loop.index('root.holdRadio(sim)') < loop.index('root.bind(sim, false)')
assert 'if (b == null || b.coexist) return;' in section(controller, '  private void syncVoiceServiceOverride(', '  void onCallEndedRefreshOverride(')
assert 'coexist ? "ims-bind-coexist" : "ims-bind"' in supervisor
assert 'requireConfigRadio(identity, config, iface);' in identity
assert 'requireConfigRadio(current, config, iface);' in identity
assert 'if (coexist) requireCoexistSession(before);' in identity
assert 'if (b.coexist) feature.rt.verifySendRoute(b);' in (APP/'NewSms.java').read_text(encoding='utf-8')

with tempfile.TemporaryDirectory(prefix='coexist-offline-') as d:
    p = Path(d) / 'CoexistAdapterTest.java'
    p.write_text(harness, encoding='utf-8')
    tools = Path(os.environ['JAVA_HOME']) / 'bin'
    subprocess.run([str(tools/'javac'), '--release', '8', '-encoding', 'UTF-8', '-d', d, str(p)], check=True)
    subprocess.run([str(tools/'java'), '-ea', '-cp', d, 'CoexistAdapterTest'], check=True, timeout=15)
