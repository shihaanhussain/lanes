import unittest,sys,os,json
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import failover as f,path_check as p

def pair():
    return [dict(idx=14,uid="a",alias="Ethernet",gw="10.0.0.1",state="Reachable",total=10,cost=0,type=6,source="10.0.0.2"),
            dict(idx=11,uid="b",alias="Wi-Fi",gw="10.0.0.1",state="Reachable",total=120,cost=60,type=71,source="10.0.0.3")]

class Paths(unittest.TestCase):
    def test_health(self):
        with patch.object(f,"snapshot",return_value=pair()):
            self.assertIn("Both gateways reachable",f.offer()["note"])
            self.assertFalse(f.offer(True)["ready"])

    def test_ambiguous(self):
        for field in ("source","idx","uid","type"):
            rows=pair()
            rows[1][field]=rows[0][field]
            with self.assertRaises(ValueError):p.validate(rows)
        with self.assertRaises(ValueError):p.validate(pair()[:1])

    def test_compare(self):
        rows=pair()
        def probe(target,row=None):
            return (row or rows[0])["source"],12.5
        with patch.object(p,"resolve",return_value=("fixture",443)),patch.object(p,"probe",side_effect=probe),patch.object(p,"routes",return_value=rows) as routes:
            result=p.compare()
            self.assertEqual(result["default"],"Ethernet")
            self.assertEqual([r["passed"] for r in result["paths"]],[3,3])
            changed=pair()
            changed[0]["total"]+=1
            routes.side_effect=[rows,changed]
            with self.assertRaises(ValueError):p.compare()
            self.assertFalse(p.LOCK.locked())

    def test_outage(self):
        with patch.object(p,"resolve"),patch.object(p,"probe",side_effect=TimeoutError):
            self.assertFalse(p.observe()["online"])
            self.assertIsNone(p.sample(pair()[0],None)["ms"])

    def test_gateway_status(self):
        script=p._GATEWAY.replace("Find-NetRoute","Find-FixtureRoute").replace("Get-NetNeighbor","Get-FixtureNeighbor")
        self.assertNotIn("-Net",script)
        fixture=r"""
function Find-FixtureRoute {
 param($RemoteIPAddress)
 if ($RemoteIPAddress -ne '192.0.2.1') {throw 'Unexpected route lookup'}
 [pscustomobject]@{IPAddress='10.0.0.2'}
 [pscustomobject]@{DestinationPrefix=$env:FIXTURE_PREFIX; NextHop='10.0.0.1'; InterfaceIndex=14; InterfaceAlias='Fixture Ethernet'}
}
function Get-FixtureNeighbor {
 param($AddressFamily,$InterfaceIndex,$IPAddress,$ErrorAction)
 if ($AddressFamily -ne 'IPv4' -or $InterfaceIndex -ne 14 -or $IPAddress -ne '10.0.0.1') {throw 'Wrong neighbor lookup'}
 if ($env:FIXTURE_STATE) {[pscustomobject]@{State=$env:FIXTURE_STATE}}
}
"""
        for state,expected in [("Reachable","reachable"),("Unreachable","unreachable"),("Stale","unknown"),("","unknown")]:
            with self.subTest(state=state):
                env={**os.environ,"FIXTURE_PREFIX":"0.0.0.0/0","FIXTURE_STATE":state}
                self.assertEqual(p.system_tools.ps(fixture+script,timeout=8,env=env),
                                 dict(state=expected,name="Fixture Ethernet"))
        env={**os.environ,"FIXTURE_PREFIX":"0.0.0.0/1","FIXTURE_STATE":"Reachable"}
        self.assertEqual(p.system_tools.ps(fixture+script,timeout=8,env=env),dict(state="unknown",name=""))

    def test_gateway_bridge_and_lock(self):
        from controls import Controls
        reading=dict(state="reachable",name="Fixture Ethernet")
        with patch.object(p.system_tools,"ps",side_effect=[RuntimeError,reading]) as ps:
            with p._GATEWAY_LOCK:
                with self.assertRaises(ValueError):
                    Controls().observe_gateway()
                ps.assert_not_called()
            with self.assertRaises(RuntimeError):
                Controls().observe_gateway()
            self.assertEqual(Controls().observe_gateway(),reading)
            ps.assert_called_with(p._GATEWAY,timeout=8)

    def test_fallback_and_restore(self):
        # Replace every networking command with a fixture before executing the transaction.
        script=f.APPLY
        for name in ["Set-NetRoute","Get-NetRoute","Get-NetAdapter","Start-Sleep"]:
            script=script.replace(name,name.replace("-","-Fixture"))
        self.assertNotIn("-Net",script)
        fixture=r"""
$script:metric=0
function Snapshot {
 $changed=$p.bad.PSObject.Copy()
 $changed.cost=$script:metric
 $changed.total=10+$script:metric
 $changed
 $p.good
}
function Set-FixtureNetRoute {param($RouteMetric,$Confirm) $script:metric=[int]$RouteMetric}
function Get-FixtureNetRoute {[pscustomobject]@{RouteMetric=$script:metric}}
function Get-FixtureNetAdapter {[pscustomobject]@{InterfaceGuid='a'}}
function Start-FixtureSleep {}
function Test-AlternatePath {return ($env:FIXTURE_RESULT -eq 'yes')}
"""
        rows=pair()
        rows[0]["state"]="Unreachable"
        plan=f.plan(rows)
        self.assertTrue(plan)
        script=script.replace("ConvertTo-Json -InputObject $keep","ConvertTo-Json -InputObject @($keep,$script:metric)")
        for flag,expected in [("yes",[True,plan["metric"]]),("no",[False,0])]:
            result=f.system_tools.ps(fixture+script,env={**os.environ,"FIXTURE_RESULT":flag,"LANES_PRIORITY":json.dumps(plan)})
            self.assertEqual(result,expected)

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
