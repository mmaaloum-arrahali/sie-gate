import unittest
from unittest.mock import patch


class FollowupsRouteTests(unittest.TestCase):
    @patch('ipbox.consultant_portal.enabled', return_value=False)
    def test_read_only_endpoint_projects_portfolio_sequences(self, _mode):
        from ipbox import server, control_followups
        handler=object.__new__(server.Handler)
        handler.path='/api/workspace/control-followups'
        handler.send_json=lambda value,status=200:(value,status)
        payload={'items':[],'summary':{'families':0,'links':0}}
        with patch.object(control_followups,'portfolio_control_followups',return_value=payload) as build, \
             patch.object(server,'_cached',side_effect=lambda key,ttl,loader:loader()):
            self.assertEqual(handler.do_GET(),(payload,200))
        build.assert_called_once_with()


if __name__=='__main__':unittest.main()
