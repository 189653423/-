package dev.idroid.hardwareprobe;

import android.content.Context;
import android.graphics.ImageFormat;
import android.graphics.Rect;
import android.hardware.*;
import android.hardware.camera2.*;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.os.*;
import android.util.Size;
import android.view.Display;
import android.hardware.display.DisplayManager;
import org.json.*;
import java.lang.reflect.Array;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Consumer;

/** Local diagnostic only: no pixel data are read or saved. */
final class HardwareProbe {
    private final Context ctx;
    private final Consumer<String> progress;
    private volatile boolean cancelled;
    private final HandlerThread cameraThread=new HandlerThread("probe-camera");
    private final HandlerThread sensorThread=new HandlerThread("probe-imu");
    private Handler cameraHandler,sensorHandler;
    private final JSONArray samples=new JSONArray(), clockSamples=new JSONArray();
    private final JSONObject report=new JSONObject();
    private final JSONArray errors=new JSONArray();
    HardwareProbe(Context c,Consumer<String> p){ctx=c.getApplicationContext();progress=p;}
    void cancel(){cancelled=true;}
    static void put(JSONObject o,String k,Object v){
        try{o.put(k,v==null?JSONObject.NULL:v);}catch(JSONException e){}
    }
    static Object json(Object v){
        if(v==null)return JSONObject.NULL;
        if(v instanceof Number){
            double d=((Number)v).doubleValue();
            return Double.isNaN(d)||Double.isInfinite(d)?JSONObject.NULL:v;
        }
        if(v instanceof Boolean||v instanceof String)return v;
        if(v instanceof Rect){Rect r=(Rect)v;return new JSONArray().put(r.left).put(r.top).put(r.right).put(r.bottom);}
        if(v instanceof Size){Size s=(Size)v;return new JSONArray().put(s.getWidth()).put(s.getHeight());}
        if(v.getClass().isArray()){
            JSONArray a=new JSONArray();for(int i=0;i<Array.getLength(v);i++)a.put(json(Array.get(v,i)));return a;
        }
        return v.toString();
    }
    static boolean relevant(String k){
        return k.startsWith("android.lens.")||k.startsWith("android.lens.info.")||
               k.startsWith("android.sensor.")||k.startsWith("android.sensor.info.")||
               k.startsWith("android.scaler.")||k.startsWith("android.control.")||
               k.startsWith("android.distortionCorrection.")||k.startsWith("android.request.")||
               k.startsWith("android.logicalMultiCamera.")||k.startsWith("android.info.")||
               k.startsWith("android.statistics.ois");
    }
    static JSONObject characteristics(CameraCharacteristics c){
        JSONObject out=new JSONObject();
        for(CameraCharacteristics.Key<?> k:c.getKeys()){
            if(!relevant(k.getName()))continue;
            try{put(out,k.getName(),json(c.get(k)));}catch(RuntimeException e){put(out,k.getName()+".error",e.toString());}
        }
        return out;
    }
    static JSONObject result(CaptureResult r){
        JSONObject o=new JSONObject();
        // Keep only small geometry, camera/IMU timing and 3A fields, not faces or images.
        for(CaptureResult.Key<?> k:r.getKeys()){
            String n=k.getName();
            if(n.equals("android.sensor.timestamp")||n.equals("android.sensor.exposureTime")||
               n.equals("android.sensor.frameDuration")||n.equals("android.sensor.rollingShutterSkew")||
               n.equals("android.sensor.sensitivity")||n.equals("android.scaler.cropRegion")||
               n.equals("android.scaler.rotateAndCrop")||n.equals("android.control.zoomRatio")||
               n.equals("android.control.videoStabilizationMode")||n.equals("android.control.aeTargetFpsRange")||
               n.equals("android.control.afState")||n.equals("android.control.aeState")||
               n.equals("android.distortionCorrection.mode")||n.equals("android.logicalMultiCamera.activePhysicalId")||
               n.startsWith("android.lens.")||n.startsWith("android.statistics.ois")){
                try{put(o,n,json(r.get(k)));}catch(RuntimeException e){put(o,n+".error",e.toString());}
            }
        }
        return o;
    }
    static Size select(Size[] sizes,int maxLong,int maxShort){
        Size best=null;long usable=0,area=Long.MAX_VALUE;
        if(sizes==null)return null;
        for(Size s:sizes){
            int w=s.getWidth(),h=s.getHeight(),l=Math.max(w,h),sh=Math.min(w,h);
            if(((w|h)&1)!=0||l>maxLong||sh>maxShort)continue;
            long a=(long)w*h,u=(long)Math.min(l,sh*4/3)*Math.min(sh,l*3/4);
            if(u>usable||(u==usable&&a<area)){best=s;usable=u;area=a;}
        }return best;
    }
    Size preview(Size[] sizes){
        DisplayManager dm=ctx.getSystemService(DisplayManager.class);
        Display d=dm==null?null:dm.getDisplay(Display.DEFAULT_DISPLAY);
        int w=1920,h=1080;
        if(d!=null){w=d.getMode().getPhysicalWidth();h=d.getMode().getPhysicalHeight();}
        return select(sizes,Math.min(1920,Math.max(w,h)),Math.min(1080,Math.min(w,h)));
    }
    static JSONObject sensorInfo(Sensor s){
        JSONObject o=new JSONObject();
        put(o,"type",s.getType());put(o,"stringType",s.getStringType());put(o,"name",s.getName());
        put(o,"vendor",s.getVendor());put(o,"version",s.getVersion());put(o,"minDelayUs",s.getMinDelay());
        put(o,"maxDelayUs",s.getMaxDelay());put(o,"resolution",json(s.getResolution()));
        put(o,"maxRange",json(s.getMaximumRange()));put(o,"powerMa",json(s.getPower()));
        put(o,"fifoMax",s.getFifoMaxEventCount());return o;
    }
    static JSONObject clock(){
        long before=SystemClock.elapsedRealtimeNanos(),mono=System.nanoTime(),after=SystemClock.elapsedRealtimeNanos();
        JSONObject o=new JSONObject();put(o,"bootBefore",before);put(o,"monotonic",mono);put(o,"bootAfter",after);return o;
    }
    JSONObject run() throws Exception{
        cameraThread.start();sensorThread.start();
        cameraHandler=new Handler(cameraThread.getLooper());sensorHandler=new Handler(sensorThread.getLooper());
        put(report,"schema","idroid.hardware-probe/1");
        put(report,"manufacturer",Build.MANUFACTURER);put(report,"model",Build.MODEL);put(report,"device",Build.DEVICE);
        put(report,"android",Build.VERSION.RELEASE);put(report,"sdk",Build.VERSION.SDK_INT);
        put(report,"firmware",Build.DISPLAY);put(report,"securityPatch",Build.VERSION.SECURITY_PATCH);
        put(report,"cameraPermission",true);put(report,"imagesStored",false);
        if(Build.VERSION.SDK_INT>=31){put(report,"socManufacturer",Build.SOC_MANUFACTURER);put(report,"socModel",Build.SOC_MODEL);}
        put(report,"errors",errors);
        SensorManager sm=ctx.getSystemService(SensorManager.class);
        JSONArray sensors=new JSONArray(),subscriptions=new JSONArray(),cams=new JSONArray(),runs=new JSONArray();
        put(report,"sensors",sensors);put(report,"sensorSubscriptions",subscriptions);
        put(report,"cameraCharacteristics",cams);put(report,"captureRuns",runs);
        put(report,"sensorSamples",samples);put(report,"clockSamples",clockSamples);
        clockSamples.put(clock());
        SensorEventListener listener=new SensorEventListener(){
            @Override public void onSensorChanged(SensorEvent e){
                if(samples.length()>=30000)return;
                JSONObject o=new JSONObject();put(o,"type",e.sensor.getType());put(o,"timestamp",e.timestamp);
                put(o,"receivedBootNs",SystemClock.elapsedRealtimeNanos());put(o,"accuracy",e.accuracy);
                put(o,"values",json(e.values));samples.put(o);
            }
            public void onAccuracyChanged(Sensor s,int a){}
        };
        try {
            if(sm!=null){
                for(Sensor s:sm.getSensorList(Sensor.TYPE_ALL))sensors.put(sensorInfo(s));
                for(int type:new int[]{1,2,4,9,10,11,14,15,16,35}){
                    Sensor s=sm.getDefaultSensor(type);
                    if(s!=null){JSONObject o=sensorInfo(s);put(o,"registered",sm.registerListener(listener,s,10000,0,sensorHandler));subscriptions.put(o);}
                }
            }
            CameraManager manager=ctx.getSystemService(CameraManager.class);
            if(manager==null)throw new IllegalStateException("CameraManager missing");
            Set<String> seen=new HashSet<>();
            String[] ids=manager.getCameraIdList();
            put(report,"publicCameraIds",json(ids));
            for(String id:ids){
                if(cancelled)break;
                try{
                    CameraCharacteristics c=manager.getCameraCharacteristics(id);
                    addCamera(manager,cams,seen,id,c,true);
                    for(String physical:c.getPhysicalCameraIds()){
                        try{addCamera(manager,cams,seen,physical,manager.getCameraCharacteristics(physical),false);}
                        catch(Exception e){errors.put("physical "+physical+": "+e);}
                    }
                }catch(Exception e){errors.put("camera "+id+": "+e);}
            }
            Set<Integer> tested=new HashSet<>();
            for(String id:ids){
                if(cancelled)break;
                try{
                    CameraCharacteristics c=manager.getCameraCharacteristics(id);
                    Integer facing=c.get(CameraCharacteristics.LENS_FACING);
                    if(facing==null||(facing!=0&&facing!=1)||tested.contains(facing))continue;
                    StreamConfigurationMap map=c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
                    if(map==null)continue;
                    Size[] sizes=map.getOutputSizes(ImageFormat.YUV_420_888);
                    Size pv=preview(sizes),still=pv;
                    int[] caps=c.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES);
                    if(caps!=null)for(int cap:caps)if(cap==CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_BURST_CAPTURE)still=select(sizes,4096,3072);
                    if(still==null)continue;if(pv==null)pv=still;tested.add(facing);
                    progress.accept((facing==1?"Задняя":"Передняя")+" камера: тест предпросмотра. Плавно поворачивай телефон.");
                    runs.put(capture(manager,id,c,pv,pv));
                    if(!cancelled&&!pv.equals(still)){
                        progress.accept((facing==1?"Задняя":"Передняя")+" камера: тест с полноразмерным потоком.");
                        runs.put(capture(manager,id,c,pv,still));
                    }
                }catch(Exception e){errors.put("capture "+id+": "+e);}
            }
        }finally{
            if(sm!=null)sm.unregisterListener(listener);
            sensorThread.quitSafely();cameraThread.quitSafely();
            sensorThread.join(3000);cameraThread.join(3000);
            clockSamples.put(clock());put(report,"cancelled",cancelled);
        }
        return report;
    }
    private void addCamera(CameraManager m,JSONArray cams,Set<String> seen,String id,CameraCharacteristics c,boolean publiclyListed){
        if(!seen.add(id))return;
        JSONObject o=new JSONObject();put(o,"id",id);put(o,"public",publiclyListed);
        put(o,"physicalIds",new JSONArray(c.getPhysicalCameraIds()));put(o,"metadata",characteristics(c));
        StreamConfigurationMap map=c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
        if(map!=null){
            JSONArray streams=new JSONArray();
            Size[] sizes=map.getOutputSizes(ImageFormat.YUV_420_888);
            if(sizes!=null)for(Size s:sizes){
                JSONObject a=new JSONObject();put(a,"size",json(s));
                try{put(a,"minFrameDurationNs",map.getOutputMinFrameDuration(ImageFormat.YUV_420_888,s));put(a,"stallDurationNs",map.getOutputStallDuration(ImageFormat.YUV_420_888,s));}catch(Exception ignored){}
                streams.put(a);
            }
            put(o,"yuvStreams",streams);
        }cams.put(o);
    }
    private JSONObject capture(CameraManager manager,String id,CameraCharacteristics info,Size pv,Size still){
        JSONObject run=new JSONObject();
        put(run,"id",id);put(run,"previewSize",json(pv));put(run,"stillSize",json(still));put(run,"clockStart",clock());
        JSONArray images=new JSONArray(),results=new JSONArray(),failures=new JSONArray();
        put(run,"images",images);put(run,"results",results);put(run,"failures",failures);
        AtomicReference<CameraDevice> device=new AtomicReference<>();
        AtomicReference<CameraCaptureSession> session=new AtomicReference<>();
        AtomicReference<String> err=new AtomicReference<>();
        java.util.concurrent.atomic.AtomicBoolean ended=new java.util.concurrent.atomic.AtomicBoolean(false);
        CountDownLatch opened=new CountDownLatch(1),configured=new CountDownLatch(1);
        ImageReader preview=null,photo=null;
        try{
            int mount=Optional.ofNullable(info.get(CameraCharacteristics.SENSOR_ORIENTATION)).orElse(0);
            int degrees=(mount+270)%360;
            Integer rotation=null;
            if(degrees!=0&&Build.VERSION.SDK_INT>=31){
                int[] modes=info.get(CameraCharacteristics.SCALER_AVAILABLE_ROTATE_AND_CROP_MODES);
                if(modes!=null){rotation=CaptureRequest.SCALER_ROTATE_AND_CROP_NONE;
                    int want=degrees==90?CaptureRequest.SCALER_ROTATE_AND_CROP_90:degrees==180?CaptureRequest.SCALER_ROTATE_AND_CROP_180:CaptureRequest.SCALER_ROTATE_AND_CROP_270;
                    for(int mode:modes)if(mode==want)rotation=want;
                }
            }
            put(run,"requestedHalRotation",rotation);put(run,"softwareRotation",rotation!=null&&rotation!=0?0:degrees);
            preview=ImageReader.newInstance(pv.getWidth(),pv.getHeight(),ImageFormat.YUV_420_888,3);
            if(!pv.equals(still))photo=ImageReader.newInstance(still.getWidth(),still.getHeight(),ImageFormat.YUV_420_888,3);
            preview.setOnImageAvailableListener(r->recordImage(r,images,0,ended),cameraHandler);
            if(photo!=null)photo.setOnImageAvailableListener(r->recordImage(r,images,1,ended),cameraHandler);
            manager.openCamera(id,new CameraDevice.StateCallback(){
                @Override public void onOpened(CameraDevice d){if(ended.get())d.close();else device.set(d);opened.countDown();}
                @Override public void onDisconnected(CameraDevice d){err.set("disconnected");d.close();opened.countDown();configured.countDown();}
                @Override public void onError(CameraDevice d,int e){err.set("camera error "+e);d.close();opened.countDown();configured.countDown();}
            },cameraHandler);
            if(!opened.await(8,TimeUnit.SECONDS)||device.get()==null)throw new IOExceptionLike("open: "+err.get());
            CameraDevice d=device.get();
            List<android.view.Surface> targets=new ArrayList<>();targets.add(preview.getSurface());if(photo!=null)targets.add(photo.getSurface());
            d.createCaptureSession(targets,new CameraCaptureSession.StateCallback(){
                @Override public void onConfigured(CameraCaptureSession s){if(ended.get())s.close();else session.set(s);configured.countDown();}
                @Override public void onConfigureFailed(CameraCaptureSession s){err.set("session configuration rejected");s.close();configured.countDown();}
            },cameraHandler);
            if(!configured.await(8,TimeUnit.SECONDS)||session.get()==null)throw new IOExceptionLike("configure: "+err.get());
            CameraCaptureSession s=session.get();
            CameraCaptureSession.CaptureCallback cb=new CameraCaptureSession.CaptureCallback(){
                @Override public void onCaptureCompleted(CameraCaptureSession s,CaptureRequest req,TotalCaptureResult r){
                    if(ended.get()||results.length()>=500)return;
                    JSONObject o=result(r);put(o,"receivedBootNs",SystemClock.elapsedRealtimeNanos());put(o,"requestTag",req.getTag());put(o,"frameNumber",r.getFrameNumber());
                    if(Build.VERSION.SDK_INT>=28){
                        JSONObject physical=new JSONObject();
                        for(Map.Entry<String,CaptureResult> p:r.getPhysicalCameraResults().entrySet())put(physical,p.getKey(),result(p.getValue()));
                        put(o,"physicalResults",physical);
                    }
                    results.put(o);
                }
                @Override public void onCaptureFailed(CameraCaptureSession s,CaptureRequest req,CaptureFailure failure){
                    if(failures.length()<50)failures.put("capture "+failure.getFrameNumber()+" reason "+failure.getReason());
                }
            };
            CaptureRequest.Builder b=d.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);b.addTarget(preview.getSurface());b.setTag("preview");
            if(Build.VERSION.SDK_INT>=31&&rotation!=null)b.set(CaptureRequest.SCALER_ROTATE_AND_CROP,rotation);
            s.setRepeatingRequest(b.build(),cb,cameraHandler);
            long start=SystemClock.elapsedRealtimeNanos();
            boolean shot=false;
            while(!cancelled&&SystemClock.elapsedRealtimeNanos()-start<5_000_000_000L){
                if(!shot&&photo!=null&&SystemClock.elapsedRealtimeNanos()-start>2_000_000_000L){
                    shot=true;
                    try{CaptureRequest.Builder p=d.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE);
                        p.addTarget(photo.getSurface());p.setTag("still");
                        if(Build.VERSION.SDK_INT>=31&&rotation!=null)p.set(CaptureRequest.SCALER_ROTATE_AND_CROP,rotation);
                        s.capture(p.build(),cb,cameraHandler);
                    }catch(Exception e){put(run,"stillError",e.toString());}
                }
                Thread.sleep(100);
            }
            put(run,"completed",!cancelled);
        }catch(Exception e){put(run,"error",e.toString());}
        finally{
            ended.set(true);
            CameraCaptureSession s=session.getAndSet(null);if(s!=null)s.close();
            CameraDevice d=device.getAndSet(null);if(d!=null)d.close();
            if(preview!=null)preview.close();if(photo!=null)photo.close();
            CountDownLatch drained=new CountDownLatch(1);cameraHandler.post(drained::countDown);
            try{drained.await(3,TimeUnit.SECONDS);}catch(InterruptedException ignored){}
            put(run,"clockEnd",clock());put(run,"imageCount",images.length());put(run,"resultCount",results.length());
        }return run;
    }
    static void recordImage(ImageReader r,JSONArray images,int stream,java.util.concurrent.atomic.AtomicBoolean ended){
        try(Image im=r.acquireNextImage()){
            if(im==null||ended.get()||images.length()>=500)return;
            JSONObject o=new JSONObject();put(o,"stream",stream);put(o,"timestamp",im.getTimestamp());
            put(o,"receivedBootNs",SystemClock.elapsedRealtimeNanos());put(o,"size",new JSONArray().put(im.getWidth()).put(im.getHeight()));
            put(o,"crop",json(im.getCropRect()));JSONArray planes=new JSONArray();
            for(Image.Plane p:im.getPlanes()){JSONObject a=new JSONObject();put(a,"rowStride",p.getRowStride());put(a,"pixelStride",p.getPixelStride());planes.put(a);}
            put(o,"planes",planes);images.put(o);
        }catch(RuntimeException ignored){}
    }
    static final class IOExceptionLike extends Exception{IOExceptionLike(String s){super(s);}}
}
