import base64,unittest
from group1_observations import SIZE,OFFSETS,BROWSE,TEXT_A,TEXT_ABC,TEXT_EMPTY,browse_location,typed_text,StableObservation,LOADING,files_loading

def fixture(refs):
    w,h=SIZE
    p=bytearray(b"\xff"*(w*h*4))
    for x,y,dx,dy,data in refs:
        expected=base64.b64decode(data,validate=True)
        if len(expected)!=108:raise ValueError("invalid reference")
        k=0
        for oy in OFFSETS:
            for ox in OFFSETS:
                i=4*(round((y+oy*dy)*h)*w+round((x+ox*dx)*w))
                p[i:i+3]=expected[k:k+3];k+=3
    return (w,h,1,p,"fixture")

class ObservationsTests(unittest.TestCase):
    def test_actual_loading_is_not_directory(self):
        self.assertTrue(files_loading(fixture(LOADING)))
        for ref in ((),BROWSE,TEXT_A,TEXT_ABC,TEXT_EMPTY):
            self.assertFalse(files_loading(fixture(ref)))
    def test_exact_and_reject_wrong_browse(self):
        self.assertEqual(browse_location(fixture(BROWSE)),((.36,.328),[0.0]*6))
        for ref in (TEXT_A,TEXT_ABC,TEXT_EMPTY):
            self.assertIsNone(browse_location(fixture(ref)))
        self.assertIsNone(browse_location(fixture(())))
    def test_exact_text_not_arbitrary_changes(self):
        for ref,text in ((TEXT_A,"a"),(TEXT_ABC,"abc"),(TEXT_EMPTY,"")):
            self.assertEqual(typed_text(fixture(ref)),text)
        self.assertIsNone(typed_text(fixture(BROWSE)))
        self.assertIsNone(typed_text(fixture(())))
    def test_late_valid_frame_and_pid_reset(self):
        s=StableObservation()
        for t in (0,12,30):
            self.assertFalse(s.update(t,123,False,3))
        self.assertFalse(s.update(31,123,True,3))
        self.assertFalse(s.update(33,123,True,3))
        self.assertFalse(s.update(34,124,True,3))
        self.assertTrue(s.update(37,124,True,3))
        self.assertFalse(s.update(38,None,False,3))
        self.assertFalse(s.update(39,124,True,3))
        self.assertTrue(s.update(42,124,True,3))
    def test_selected_browse_is_not_destination(self):
        from group1_observations import BROWSE_SELECTED,browse_selected
        self.assertTrue(browse_selected(fixture(BROWSE_SELECTED)))
        self.assertFalse(browse_selected(fixture(BROWSE)))
        self.assertIsNone(browse_location(fixture(BROWSE_SELECTED)))
        self.assertFalse(browse_selected(fixture(LOADING)))

class LaunchPrerequisiteTests(unittest.TestCase):
    def test_native_launch_waits_for_exact_prerequisites(self):
        import group1_panel as panel
        import tempfile
        from pathlib import Path
        from unittest.mock import patch,Mock
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);logdir=root/"private/var/tmp";logdir.mkdir(parents=True)
            marker=root/"private/var/idroid/home-ready";marker.parent.mkdir();marker.touch()
            required={"phase7-account-startup.log":"startup-probe-finished",
                      "phase7-socket-activation.log":"activation=pass",
                      "phase7-local-files.log":"local-finished=1",
                      "phase7-fileport-capability.log":"fileport-capability-finished=1"}
            for name,value in required.items():
                self.assertFalse(panel.local_launch_ready(root,"files"))
                (logdir/name).write_text(value+"\n")
            self.assertTrue(panel.local_launch_ready(root,"files"))
            (logdir/"phase7-fileport-capability.log").write_text("fileport-capability-failed=synthetic\n")
            self.assertTrue(panel.local_launch_ready(root,"files"))
            (logdir/"phase7-fileport-capability.log").write_text("not-fileport-capability-finished=1\n")
            self.assertFalse(panel.local_launch_ready(root,"files"))
            (logdir/"phase7-fileport-capability.log").write_text("fileport-capability-finished=1\n")
            control=Mock();control.send.return_value=True
            j=panel.Journey(root,root,"files",control)
            j.since=0
            with patch.object(panel,"fresh_live",return_value={"pid":0}) as live, patch.object(panel,"stable_pid",return_value=None), patch.object(panel,"home_scores",return_value=[0]*3), patch.object(panel,"matches_home",return_value=True), patch.object(panel,"save"), patch.object(panel.time,"monotonic") as clock:
                for t in (100,110,129):
                    clock.return_value=t;j.update(Mock(),fixture(()))
                control.send.assert_not_called()
                live.return_value={"pid":55}
                clock.return_value=130;j.update(Mock(),fixture(()))
                control.send.assert_not_called()
                live.return_value={"pid":0}
                clock.return_value=159;j.update(Mock(),fixture(()))
                control.send.assert_not_called()
                clock.return_value=160;j.update(Mock(),fixture(()))
                control.send.assert_called_once()
                self.assertEqual(j.phase,"app-root")

    def test_watchdog_matches_exact_target_and_both_phases(self):
        from group1_contract import target_watchdogs
        prefix="terminate_with_payload: process-launch watchdog transgression: app<"
        files=prefix+"com.apple.DocumentsApp(FIXTURE)>:123"
        scene=files.replace("process-launch","scene-create")
        other=prefix+"com.apple.Preferences(FIXTURE)>:124"
        unrelated=prefix+"com.apple.DocumentsAppExtension(FIXTURE)>:125"
        boot="\n".join((files,scene,other,unrelated))
        self.assertEqual(target_watchdogs(boot,"files"),[files,scene])
        self.assertEqual(target_watchdogs(boot,"account-keyboard"),[other])
        self.assertEqual(target_watchdogs(boot,"contacts"),[])
        self.assertEqual(target_watchdogs(boot,"provider"),[])

class JourneyReplayTests(unittest.TestCase):
    def test_late_browse_drives_one_guarded_tap(self):
        import group1_panel as panel
        from pathlib import Path
        from unittest.mock import patch,Mock
        j=panel.Journey(Path("/unused"),Path("/unused"),"files")
        j.phase="browse";j.since=0;j.pid=123
        old=fixture(());known=fixture(BROWSE);sock=Mock()
        with patch.object(panel,"fresh_live",return_value={"pid":123}), patch.object(panel,"stable_pid",return_value=123), patch.object(panel,"home_scores",return_value=[100]*3), patch.object(panel,"matches_home",return_value=False), patch.object(panel,"tap") as tap, patch.object(panel,"verify_destination_once") as verify, patch.object(panel.time,"monotonic") as clock:
            # Early blank/error frames are not terminal failures and never OCR.
            for t in (12,30,50):
                clock.return_value=t;j.update(sock,old)
            tap.assert_not_called();verify.assert_not_called()
            self.assertEqual(j.phase,"browse")
            clock.return_value=60;j.update(sock,known);tap.assert_not_called()
            clock.return_value=62;j.update(sock,known);tap.assert_not_called()
            # A transient invalid frame resets the stable observation.
            clock.return_value=63;j.update(sock,old)
            clock.return_value=70;j.update(sock,known);tap.assert_not_called()
            clock.return_value=73;j.update(sock,known)
            tap.assert_called_once()
            self.assertEqual(tap.call_args.args[2],"local-location-tap")
            self.assertEqual(tap.call_args.args[4],(.36,.328))
            self.assertEqual(j.phase,"local-location")
            # No positive acceptance on a blank/unknown destination.
            clock.return_value=110;j.update(sock,old)
            verify.assert_not_called();self.assertFalse(j.done)
    def test_selected_browse_never_consumes_destination_recognition(self):
        import group1_panel as panel
        from group1_observations import BROWSE_SELECTED
        from pathlib import Path
        from unittest.mock import patch,Mock
        j=panel.Journey(Path("/unused"),Path("/unused"),"files")
        j.phase="local-location";j.since=0;j.pid=123
        frame=fixture(BROWSE_SELECTED);sock=Mock()
        with patch.object(panel,"fresh_live",return_value={"pid":123}), patch.object(panel,"stable_pid",return_value=123), patch.object(panel,"home_scores",return_value=[100]*3), patch.object(panel,"matches_home",return_value=False), patch.object(panel,"save") as save, patch.object(panel,"verify_destination_once") as verify, patch.object(panel.time,"monotonic") as clock:
            for t in (10,45,129):
                clock.return_value=t;j.update(sock,frame)
            verify.assert_not_called();save.assert_not_called()
            self.assertFalse(j.ocr_used);self.assertFalse(j.done)
            clock.return_value=130;j.update(sock,frame)
            self.assertEqual(j.phase,"local-selection-timeout")
            self.assertEqual(save.call_args.args[1],"local-selection-timeout")
            verify.assert_not_called()

    def test_loading_never_consumes_destination_recognition(self):
        import group1_panel as panel
        from pathlib import Path
        from unittest.mock import patch,Mock
        j=panel.Journey(Path("/unused"),Path("/unused"),"files")
        j.phase="local-location";j.since=0;j.pid=123
        frame=fixture(LOADING);sock=Mock()
        with patch.object(panel,"fresh_live",return_value={"pid":123}), patch.object(panel,"stable_pid",return_value=123), patch.object(panel,"home_scores",return_value=[100]*3), patch.object(panel,"matches_home",return_value=False), patch.object(panel,"save") as save, patch.object(panel,"verify_destination_once") as verify, patch.object(panel.time,"monotonic") as clock:
            for t in (10,45,129):
                clock.return_value=t;j.update(sock,frame)
            verify.assert_not_called();save.assert_not_called()
            self.assertFalse(j.ocr_used);self.assertFalse(j.done)
            clock.return_value=130;j.update(sock,frame)
            self.assertEqual(j.phase,"local-loading-timeout")
            self.assertEqual(save.call_args.args[1],"local-loading-timeout")
            verify.assert_not_called()
    def test_individual_backspace_and_fallback_are_separate(self):
        import group1_panel as panel
        from pathlib import Path
        from unittest.mock import patch,Mock
        j=panel.Journey(Path("/unused"),Path("/unused"),"account-keyboard")
        j.phase="delete-characters";j.since=0;j.pid=123;j.baseline=bytes([0,0,0])
        sock=Mock();f=fixture(())
        # Controlled observations test sequencing, not native input delivery.
        cases=[(3,10,b"abc","abc"),(6,10,b"abc","abc"),
               (16,11,b"abc","abc"),(20,12,b"ab ",None),
               (23,12,b"ab ",None),(26,13,b"a  ","a"),
               (29,13,b"a  ","a"),(32,14,b"   ","")]
        with patch.object(panel,"fresh_live",return_value={"pid":123}), patch.object(panel,"stable_pid",return_value=123), patch.object(panel,"home_scores",return_value=[100]*3), patch.object(panel,"matches_home",return_value=False), patch.object(panel,"settings_scores",return_value=[100]*4), patch.object(panel,"glyph_scores",return_value=[0]*7), patch.object(panel,"save"), patch.object(panel,"tap") as tap, patch.object(panel,"key") as key, patch.object(panel,"typed_text") as typed, patch.object(panel,"deletion_pixels") as pixels, patch.object(panel.time,"monotonic") as clock:
            for t,seq,field,state in cases:
                clock.return_value=t;typed.return_value=state;pixels.return_value=field
                j.update(sock,(f[0],f[1],seq,f[3],f[4]))
                if t==6:self.assertEqual(key.call_count,1)
            self.assertEqual(key.call_count,3)
            tap.assert_called_once()
            self.assertEqual(j.delete_modes,["touch","hid","hid"])
            self.assertEqual(j.phase,"cleared")
    def test_exact_input_does_not_accept_random_pixel_change(self):
        import group1_panel as panel
        from pathlib import Path
        from unittest.mock import patch,Mock
        j=panel.Journey(Path("/unused"),Path("/unused"),"account-keyboard")
        j.phase="typed-a";j.since=0;j.pid=123;j.baseline=panel.field_pixels(fixture(TEXT_EMPTY))
        sock=Mock();wrong=fixture(TEXT_ABC);right=fixture(TEXT_A)
        with patch.object(panel,"fresh_live",return_value={"pid":123}),patch.object(panel,"stable_pid",return_value=123),patch.object(panel,"home_scores",return_value=[100]*3),patch.object(panel,"matches_home",return_value=False),patch.object(panel,"settings_scores",return_value=[100]*4),patch.object(panel,"save"),patch.object(panel,"key") as key,patch.object(panel,"difference",return_value=2.0),patch.object(panel.time,"monotonic",return_value=10):
            j.update(sock,wrong);key.assert_not_called()
            self.assertEqual(j.phase,"typed-a")
            j.update(sock,right)
            self.assertEqual([x.args[1] for x in key.call_args_list],[5,6])
            self.assertEqual(j.phase,"typed-abc")

if __name__=="__main__":unittest.main()
