import copy
import json
from pathlib import Path
import tempfile
import unittest
from windows.workflows import read_flow, decode_flow, flow_document, atomic_json


class FlowFiles(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(Path('tests/fixtures/windows-flow.json').read_text())

    def test_roundtrip_preserves_steps_areas_model_and_text(self):
        name, take, model = decode_flow(self.fixture)
        doc = flow_document(name, take, model, '1.2.0')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'flow.waymark.json'
            atomic_json(path, doc)
            self.assertEqual(read_flow(path), (name, take, model))
        self.assertEqual(take['clicks'][0]['markedArea'], self.fixture['take']['clicks'][0]['markedArea'])
        self.assertEqual(take['clicks'][2]['clipText'], 'sample only')
        take['clicks'].clear()
        self.assertEqual(len(self.fixture['take']['clicks']), 4)

    def test_legacy_take_and_profile(self):
        self.assertEqual(decode_flow(self.fixture['take'])[1], self.fixture['take'])
        profile = dict(id='ignored', name='Legacy', take=self.fixture['take'], model=self.fixture['model'])
        self.assertEqual(decode_flow(profile)[0], 'Legacy')

    def test_rejects_foreign_version_invalid_model_and_bad_file(self):
        with self.assertRaises(ValueError):
            read_flow('tests/fixtures/mac-flow.json')
        for update in [dict(version=99), dict(name=''), dict(model={'medianSpeedPxS': 'invalid'}), dict(model={'landingOffsetMean': [0]})]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                decode_flow({**self.fixture, **update})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'broken.json'
            path.write_text('{bad')
            with self.assertRaises(ValueError):
                read_flow(path)

    def test_invalid_area_never_exports(self):
        doc = copy.deepcopy(self.fixture)
        doc['take']['clicks'][0]['markedArea']['selection']['width'] = -1
        with self.assertRaises(ValueError):
            flow_document(doc['name'], doc['take'], doc['model'], '1.2.0')
