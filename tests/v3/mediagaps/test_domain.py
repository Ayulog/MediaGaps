import unittest
from datetime import date
import bootstrap
from mediagaps.domain.models import TitleKey, Unit, DomainError, eligibility, build_inventory
from mediagaps.domain.gaps import report_units, summary, is_ignored, missing_seasons
from mediagaps.domain.actions import action_state, creation_options

TODAY = date(2026, 11, 11)
def movie(n): return Unit(TitleKey('tmdb', 'movie', str(n)))
def episode(n, season=1): return Unit(TitleKey('tmdb', 'tv', '201'), season, n)
def item(id, kind='Movie', tmdb='101', **extra):
    return {'Id':str(id),'Type':kind,'ProviderIds':{'Tmdb':tmdb},'server_id':'emby-1',
            'library_ids':['a'],'IsFolder':kind=='Series','LocationType':'FileSystem',**extra}
def ep(id,n,end=None,season=1):
    return item(id,'Episode','999999',SeriesId='series',ParentIndexNumber=season,IndexNumber=n,IndexNumberEnd=end)


class DomainTests(unittest.TestCase):
    def test_verified_emby_omission_contract(self):
        row=item('1');row.pop('LocationType')
        self.assertFalse(build_inventory([row]).evidence)
        self.assertFalse(build_inventory([row],emby_version='unknown').evidence)
        evidence=build_inventory([row],emby_version='4.10.2.0').evidence
        self.assertEqual(evidence[movie(101)][0]['existence_basis'],'emby-4.10.2.0-virtual-only')
        for changes in ({'LocationType':'Virtual'},{'IsVirtualItem':True},{'IsFolder':True},{'LocationType':None}):
            self.assertFalse(build_inventory([{**row,**changes}],emby_version='4.10.2.0').evidence)

    def test_identity_namespaces(self):
        self.assertNotEqual(movie(201).title,episode(1).title)
        self.assertEqual(TitleKey('tmdb','movie','101').media_source,'themoviedb')
        for bad in ('0','',' 1','-1','abc'):
            with self.assertRaises(DomainError): TitleKey('tmdb','movie',bad)

    def test_dates_and_buffer(self):
        self.assertEqual(eligibility('2026-11-10',TODAY),'eligible')
        self.assertEqual(eligibility('2026-11-11',TODAY),'future')
        for d in ('2026','2026-11','2026-02-30','2026-1-01',None): self.assertEqual(eligibility(d,TODAY),'unknown_date')

    def test_mov_a(self):
        inv=build_inventory([item('1'),item('2',library_ids=['4k'])],complete=True)
        expected=[(movie(n),{'date':'2020-01-01' if n<104 else ('2027-01-01' if n==104 else None)}) for n in range(101,106)]
        rows=report_units(expected,inv,TODAY,verified_absent=[movie(n).key for n in range(101,106)],ignored=[movie(102).key],covered=[movie(103).key])
        s=summary(rows)
        self.assertEqual((s['expected'],s['owned'],s['missing'],s['actionable']),(3,1,2,0))
        self.assertAlmostEqual(s['completion'],1/3)
        self.assertEqual((s['future'],s['unknown_date']),(1,1))

    def test_tv_a_series_identity_and_cross_episode(self):
        items=[item('series','Series','201'),ep('12',1,2),ep('3',3),ep('3copy',3)]
        items += [ep(str(n),n) for n in (4,6,7,9,10)]
        inv=build_inventory(items,complete=True)
        expected=[(episode(n),{'date':'2020-01-01'}) for n in range(1,11)]
        rows=report_units(expected,inv,TODAY,verified_absent=[episode(n).key for n in range(1,11)])
        self.assertEqual([r['episode'] for r in rows if r['inventory_state']=='missing'],[5,8])
        self.assertEqual(summary(rows)['completion'],.8)
        self.assertEqual(inv.evidence[episode(1)],inv.evidence[episode(2)])

    def test_tv_b_missing_season(self):
        units=[episode(n,2) for n in (1,2,3)]
        rows=report_units([(u,{'date':'2020-01-01'}) for u in units],build_inventory([],True),TODAY,verified_absent=[u.key for u in units])
        self.assertEqual(len(missing_seasons(rows)),1)
        self.assertEqual(summary(rows)['missing'],3)

    def test_numbering_invalid_entire_range_rejected(self):
        for bad in [ep('bad',5,2),ep('bad',1,9999),ep('bad',1,season=None),ep('bad',True)]:
            inv=build_inventory([item('series','Series','201'),bad],True)
            self.assertEqual(inv.evidence,{})
            rows=report_units([(episode(1),{'date':'2020-01-01'})],inv,TODAY,verified_absent=[episode(1).key])
            self.assertEqual(rows[0]['inventory_state'],'unverified')

    def test_partial_coverage_preserves_positive(self):
        inv=build_inventory([item('1')],False)
        rows=report_units([(movie(n),{'date':'2020-01-01'}) for n in (101,102)],inv,TODAY,verified_absent=[movie(102).key])
        self.assertEqual([r['inventory_state'] for r in rows],['owned','unverified'])
        self.assertIsNone(summary(rows)['completion'])

    def test_remote_strm_not_excluded(self):
        inv=build_inventory([item('strm',LocationType='Remote')],True)
        self.assertIn(movie(101),inv.evidence)

    def test_virtual_does_not_count(self):
        inv=build_inventory([item('virtual',LocationType='Virtual')],True)
        self.assertNotIn(movie(101),inv.evidence)

    def test_unknown_identity_blocks_absence(self):
        inv=build_inventory([item('unknown',tmdb='')],True)
        rows=report_units([(movie(101),{'date':'2020-01-01'})],inv,TODAY,verified_absent=[movie(101).key])
        self.assertEqual(rows[0]['inventory_state'],'unverified')

    def test_duplicate_pages_and_library_members(self):
        a=item('1'); b=item('1',library_ids=['b'])
        inv=build_inventory([a,b],True)
        self.assertEqual(len(inv.evidence[movie(101)]),1)
        self.assertEqual(inv.evidence[movie(101)][0]['library_ids'],['a','b'])

    def test_same_item_changed_during_scan(self):
        inv=build_inventory([item('1'),item('1',tmdb='102')],True)
        self.assertEqual(inv.evidence,{})
        self.assertIn('movie',inv.uncertain_types)

    def test_multiple_series_items(self):
        inv=build_inventory([item('series','Series','201'),item('series2','Series','201'),ep('a',1),dict(ep('b',2),SeriesId='series2')],True)
        self.assertEqual(set(inv.evidence),{episode(1),episode(2)})

    def test_out_of_range_taints_season(self):
        inv=build_inventory([item('series','Series','201'),ep('a',100)],True)
        rows=report_units([(episode(1),{'date':'2020-01-01'})],inv,TODAY,verified_absent=[episode(1).key])
        self.assertEqual(rows[0]['inventory_state'],'unverified')

    def test_target_recheck_required(self):
        rows=report_units([(movie(1),{'date':'2020-01-01'})],build_inventory([],True),TODAY)
        self.assertEqual(rows[0]['inventory_state'],'unverified')

    def test_future_owned_remains_owned(self):
        rows=report_units([(movie(101),{'date':None})],build_inventory([item('1')],True),TODAY)
        self.assertEqual(rows[0]['inventory_state'],'owned')
        self.assertIsNone(summary(rows)['completion'])

    def test_partial_coverage_cannot_report_100_percent(self):
        rows=report_units([(movie(101),{'date':'2020-01-01'})],build_inventory([item('1')],False),TODAY)
        self.assertIsNone(summary(rows,inventory_complete=False)['completion'])

    def test_ignore_parent_child_independent(self):
        row={'media_source':'themoviedb','media_type':'tv','media_id':'201','season':1,'key':episode(1).key}
        parent={'kind':'title','target':episode(1).title.key,'active':True}
        child={'kind':'unit','target':episode(1).key,'active':False}
        self.assertTrue(is_ignored(row,[parent,child]))
        parent['active']=False;child['active']=True
        self.assertTrue(is_ignored(row,[parent,child]))

    def test_gap_options_override_upgrade_defaults(self):
        opts=creation_options({'media_source':'themoviedb','media_type':'movie','media_id':'101','title':'test'},'fill_gap')
        self.assertEqual((opts['best_version'],opts['best_version_full']),(0,0))
        self.assertNotIn('season',opts)

    def test_note_workaround_not_supported(self):
        t={'media_source':'themoviedb','media_type':'tv','media_id':'201','title':'test','season':1}
        for mode in ('selected_only','frozen_current',None):
            with self.assertRaises(DomainError): creation_options(t,'fill_gap',mode)
        self.assertNotIn('note',creation_options(t,'fill_gap','follow_season'))

    def test_batch_states(self):
        cases=[(['QUEUED'],'QUEUED'),(['CANCELLED'],'CANCELLED'),(['UNKNOWN','CANCELLED'],'RECONCILING'),
               (['CREATED','CANCELLED'],'COMPLETED_WITH_ERRORS'),(['CREATED','SKIPPED'],'COMPLETED'),(['QUEUED','CREATED'],'RUNNING')]
        for states,want in cases: self.assertEqual(action_state(states),want)

if __name__=='__main__': unittest.main()
