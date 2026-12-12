import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'scripts'))
from qt_identity import identity,release_identity,validate_snapshot,validate_inputs
from qt_abi import qt_symbols,validate

class QtAbi(unittest.TestCase):
    def snapshots(self):
        result={}
        for arch in ('x86_64','aarch64'):
            libraries={f'libQt6{x}.so.6':dict(version='6.11.3',object=x+'1') for x in ('Core','Gui','Quick','Qml')}
            result[arch]=dict(architecture=arch,deployments=dict(sdk_commit='sdk1',platform_commit='platform1'),
                 sdk=dict(qt_version='6.11.3',libraries=libraries,private_headers={x:x+'-headers' for x in ('Core','Gui','Quick','Qml')}),
                 platform=dict(qt_version='6.11.3',libraries=copy.deepcopy(libraries),private_headers={}))
        return result
    def test_real_symbol_format(self):
        text='00000000 DF *UND* 00000000 (Qt_6_PRIVATE_API) _ZN19QRhiGles2InitParamsC1Ev\n00000001 g DF .text 00000012 Qt_6_PRIVATE_API _ZN19QRhiGles2InitParamsC1Ev'
        imports=qt_symbols(text,True);exports=qt_symbols(text,False)
        private,failures=validate(imports,exports,'6.11.3','6.11.3')
        self.assertEqual(len(private),1);self.assertFalse(failures)
    def test_generic_private_tag_does_not_allow_patch_mismatch(self):
        symbols={('Qt_6_PRIVATE_API','private_symbol')}
        self.assertTrue(validate(symbols,symbols,'6.11.3','6.11.4')[1])
    def test_missing_private_export(self):
        self.assertTrue(validate({('Qt_6_PRIVATE_API','missing')},set(),'6.11.3','6.11.3')[1])
    def test_unrelated_deployment_metadata_does_not_rebuild(self):
        a=self.snapshots();b=copy.deepcopy(a)
        b['x86_64']['deployments']['platform_commit']='different-runtime-metadata'
        b['aarch64']['deployments']['sdk_commit']='different-sdk-metadata'
        self.assertEqual(release_identity(a),release_identity(b))
    def test_qt_binary_or_private_header_change_changes_identity(self):
        a=self.snapshots()
        for kind in ('library','header','qml','plugins'):
            b=copy.deepcopy(a)
            if kind=='library':
                for section in ('sdk','platform'):b['x86_64'][section]['libraries']['libQt6Gui.so.6']['object']='changed'
            elif kind=='header':b['x86_64']['sdk']['private_headers']['Gui']='changed'
            else:b['aarch64']['platform']['runtime_trees']={kind:'changed'}
            validate_snapshot(b['x86_64'])
            self.assertNotEqual(release_identity(a),release_identity(b))
    def test_mismatched_sdk_runtime_blocks_before_compilation(self):
        snapshot=self.snapshots()['x86_64'];snapshot['platform']['libraries']['libQt6Gui.so.6']['object']='different'
        with self.assertRaises(ValueError):validate_snapshot(snapshot)
    def test_stale_snapshot_cannot_describe_new_pins(self):
        snapshot=self.snapshots()['x86_64'];snapshot['identity']=identity(snapshot)
        with self.assertRaises(ValueError):validate_inputs(snapshot,'x86_64',dict(sdk_commit='different',platform_commit='platform1'))
    def test_snapshot_identity_is_verified(self):
        snapshot=self.snapshots()['x86_64'];snapshot['identity']='incorrect'
        with self.assertRaises(ValueError):validate_inputs(snapshot,'x86_64',snapshot['deployments'])
    def test_current_snapshots(self):
        for snapshot in self.snapshots().values():validate_snapshot(snapshot)
