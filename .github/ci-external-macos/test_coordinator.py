from datetime import datetime, timezone, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from ledger import Ledger
import coordinator as m

SHA='a'*40
TAG='0.9.9'
RID='a1234567-1234-1234-1234-123456789012'
NOW=datetime(2026,12,29,tzinfo=timezone.utc)


def settings(codemagic=250,circleci=150):
    return {'verified_at':NOW.isoformat(),'config':{'codemagic_app_id':m.APP_ID,'circleci_project_slug':m.PROJECT},
            'budgets':{k:{'remaining_minutes':v,'verified':True,'paid_overage_disabled':True} for k,v in [('codemagic',codemagic),('circleci',circleci)]}}


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.ledger=Ledger(Path(tmp.name)/'ledger.db',initialize=True);self.addCleanup(self.ledger.close)
        self.env={'CIRCLECI_TOKEN':'fake-cc','CODEMAGIC_API_TOKEN':'fake-cm'}

    def submit(self, s, transport, ref=TAG, sha=SHA):
        return m.submit(self.ledger,s,120,ref,sha,transport,self.env,NOW,release_gate=lambda ref,sha: True)

    def test_production_requires_verified_github_failure(self):
        post=Mock()
        with self.assertRaises(ValueError):
            m.submit(self.ledger,settings(),120,TAG,SHA,post,self.env,NOW)
        with self.assertRaises(ValueError):
            m.submit(self.ledger,settings(),120,TAG,SHA,post,self.env,NOW,
                     release_gate=Mock(side_effect=ValueError("not a capacity issue")))
        post.assert_not_called()
        self.assertIsNone(self.ledger.get(TAG,SHA))

    def test_development_branch_cannot_submit(self):
        post=Mock()
        with self.assertRaises(ValueError):
            self.submit(settings(),post,ref="ci/runner-modernization")
        post.assert_not_called()
        self.assertIsNone(self.ledger.active())

    def test_primary_one_post(self):
        post=Mock(return_value={'data':{'id':'cm-id'}})
        r=self.submit(settings(),post); self.assertEqual(r['provider'],'codemagic'); post.assert_called_once()
        self.assertEqual(post.call_args.args[1],'POST');self.assertEqual(post.call_args.args[4]['tag'],TAG)
        with self.assertRaises(ValueError): self.submit(settings(),post,ref='0.9.10')
        self.assertEqual(post.call_count,1)

    def test_circleci_fallback_only_on_budget(self):
        post=Mock(return_value={'id':RID});r=self.submit(settings(20),post)
        self.assertEqual(r['provider'],'circleci');self.assertEqual(r['remote_id'],RID);post.assert_called_once()

    def test_post_error_locks_both_providers(self):
        post=Mock(side_effect=TimeoutError())
        with self.assertRaises(RuntimeError): self.submit(settings(),post)
        self.assertEqual(self.ledger.get(TAG,SHA)['state'],'unknown')
        with self.assertRaises(ValueError): self.submit(settings(0),post,ref='0.9.10')
        post.assert_called_once()

    def test_stale_snapshot_and_missing_token(self):
        post=Mock();s=settings();s['verified_at']=(NOW-timedelta(minutes=31)).isoformat()
        with self.assertRaises(ValueError):self.submit(s,post)
        self.env.pop('CODEMAGIC_API_TOKEN')
        with self.assertRaises(ValueError):self.submit(settings(),post)
        self.assertIsNone(self.ledger.get(TAG,SHA));post.assert_not_called()

    def test_insufficient_credit_no_post(self):
        post=Mock();r=self.submit(settings(10,10),post);self.assertEqual(r['provider'],'none');post.assert_not_called()

    def test_circleci_reconcile_terminal(self):
        self.submit(settings(0),Mock(return_value={'id':RID}))
        pipeline={'id':RID,'project_slug':m.PROJECT,'vcs':{'revision':SHA,'tag':TAG}}
        get=Mock(side_effect=[pipeline,{'items':[{'name':'external-macos','status':'running'}]},pipeline,{'items':[{'name':'external-macos','status':'success'}]}])
        r=m.reconcile(self.ledger,TAG,SHA,get,self.env);self.assertEqual(r['state'],'submitted')
        r=m.reconcile(self.ledger,TAG,SHA,get,self.env);self.assertEqual(r['outcome'],'success');self.assertFalse(r['packages_verified'])
        self.assertEqual(self.ledger.get(TAG,SHA)['state'],'terminal')

    def test_unexpected_codemagic_app_not_submitted(self):
        post=Mock();s=settings();s['config']['codemagic_app_id']='other'
        with self.assertRaises(ValueError):self.submit(s,post)
        post.assert_not_called()
        self.assertIsNone(self.ledger.get(TAG,SHA))

    def test_codemagic_terminal(self):
        self.submit(settings(),Mock(return_value={'data':{'id':'cm-id'}}))
        get=Mock(return_value={'data':{'id':'cm-id','status':'finished','app_id':m.APP_ID,
                                      'workflow':{'id':'eink-macos'},'commit':{'hash':SHA},'tag':TAG}})
        r=m.reconcile(self.ledger,TAG,SHA,get,self.env);self.assertEqual(r['outcome'],'success');self.assertFalse(r['packages_verified'])

    def test_codemagic_wrong_terminal_revision_keeps_lock(self):
        self.submit(settings(),Mock(return_value={'data':{'id':'cm-id'}}))
        data={'id':'cm-id','status':'finished','app_id':m.APP_ID,
              'workflow':{'id':'eink-macos'},'commit':{'hash':'b'*40},'tag':TAG}
        with self.assertRaises(ValueError):m.reconcile(self.ledger,TAG,SHA,Mock(return_value={'data':data}),self.env)
        self.assertEqual(self.ledger.get(TAG,SHA)['state'],'submitted')

    def test_mismatched_remote_keeps_lock(self):
        self.submit(settings(),Mock(return_value={'data':{'id':'cm-id'}}))
        with self.assertRaises(ValueError):m.reconcile(self.ledger,TAG,SHA,Mock(return_value={'data':{'id':'other','status':'finished'}}),self.env)
        self.assertEqual(self.ledger.get(TAG,SHA)['state'],'submitted')

if __name__=='__main__':unittest.main()
