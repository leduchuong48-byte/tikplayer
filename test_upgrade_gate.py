"""The elapsed observation period and failures cannot be bypassed by deployment."""
import unittest
from ops.gray_monitor import gate_passes, GATE_SECONDS


class GrayGateTest(unittest.TestCase):
    def state(self,failures=0,samples=2880):
        return {'started_at':1000,'samples':samples,'sources':{'NAS':{
            'success':samples-failures,'total':samples,'consecutive_failures':0}}}

    def test_never_promotes_early_even_with_enough_samples(self):
        self.assertFalse(gate_passes(self.state(),1000+GATE_SECONDS-1))

    def test_accepts_at_most_fourteen_failures_in_2880_samples(self):
        self.assertTrue(gate_passes(self.state(14),1000+GATE_SECONDS))
        self.assertFalse(gate_passes(self.state(15),1000+GATE_SECONDS))

    def test_missing_observations_do_not_count_as_success(self):
        self.assertFalse(gate_passes(self.state(samples=1000),1000+GATE_SECONDS))

    def test_current_failure_or_a_failed_source_blocks_switch(self):
        state=self.state()
        state['sources']['NAS']['consecutive_failures']=1
        self.assertFalse(gate_passes(state,1000+GATE_SECONDS))
        state=self.state()
        state['sources']['other']={'success':0,'total':2880,'consecutive_failures':2880}
        self.assertFalse(gate_passes(state,1000+GATE_SECONDS))
