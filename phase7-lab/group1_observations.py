"""Pure Group 1 observations, sampled from actual original firmware scanouts.
No OCR, guest execution, fake frame generation or changed-frame-only acceptance.
The caller still verifies native PID, route and all existing startup gates.
"""
import base64
SIZE=(1170,2532)
OFFSETS=(-2.5,-1.5,-.5,.5,1.5,2.5)

# Artifact 16743399161: latest.png
BROWSE=(
    (0.16,0.148,0.012,0.0075,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3AAAAAAAAAAAA8vL3AAAAvLzAAAAA8vL3AAAA8vL3AAAA8vL3AAAAAAAAAAAA8vL3IiIj8vL38vL38vL38vL38vL38vL3"),
    (0.2,0.272,0.01,0.005,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3T09Q8vL38vL3AAAAAAAA8vL3T09Q8vL38vL3CQkKsbG08vL3T09Q8vL38vL3r6+y8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3"),
    (0.122,0.328,0.004,0.004,"v+H/v+H/AIj/AIj/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/v+H/C47/AIj/AIj/AIj/v+H/"),
    (0.3,0.328,0.012,0.004,"////////////////////////AAAA////AAAA////////////////////AAAA////AAAA////////////AAAAAAAA////////////AAAAAAAA////////////////////////AAAA////////"),
    (0.45,0.328,0.01,0.004,"////////////////////////////////////////////////AAAAAAAA////AAAA////////AAAA////AAAAAAAAjY2N////AAAA////////ioqK////////////////////////////////"),
    (0.3,0.39,0.01,0.004,"////////////////////////////////////////////1dXVAAAAAAAA////cXFx////NDQ0LS0tLS0t////////////ysrKAAAAAAAA////////////AAAA////////////////////////"),
)

# Artifact 16742368701: typed-a.png
TEXT_A=(
    (0.16,0.502,0.006,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3AAAAHR0e7e3y8vL38vL38vL32trfQkJEAAAA8vL38vL3iYmL8vL38vL3AAAA8vL38vL38vL3AAAA4+PoAAAA8vL38vL3"),
    (0.19,0.502,0.004,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3"),
    (0.22,0.502,0.006,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3"),
    (0.27,0.502,0.006,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3"),
    (0.37,0.502,0.01,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3"),
)

# Artifact 16742368701: typed-abc.png
TEXT_ABC=(
    (0.16,0.502,0.006,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3RERG8vL38vL3AAAAHR0e7e3yRERGAAAA8vL32trfQkJEAAAARERG8vL3iYmL8vL38vL3AAAARERG8vL38vL3AAAA4+PoAAAARERG8vL3"),
    (0.19,0.502,0.004,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3UVFSAAAA8vL38vL329vgAAAA8vL38vL3AAAA8vL3AAAA8vL38vL38vL3AAAA8vL3AAAA8vL3AAAAX19h8vL38vL38vL3XV1f"),
    (0.22,0.502,0.006,0.003,"8vL38vL3b4308vL38vL38vL38vL38vL3b4308vL38vL38vL3Q0NFGxsbb4308vL38vL38vL38vL38vL3b4308vL38vL38vL38vL32dneb4308vL38vL38vL3AAAA8vL3b4308vL38vL38vL3"),
    (0.27,0.502,0.006,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3"),
    (0.37,0.502,0.01,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3"),
)

# Artifact 16742368701: empty-keyboard.png
TEXT_EMPTY=(
    (0.16,0.502,0.006,0.003,"b4308vL38vL38vL38vL38vL3b4307u7z8vL38vL38vL38vL3b4307u7z8vL38vL38vL33Nzib4307u7z8vL38vL38vL33Nzib4307u7z8vL38vL38vL33Nzib430vLzBvLzBvLzB8vL33Nzi"),
    (0.19,0.502,0.004,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL309PYvLzB8PD1wcHHwcHGvLzB8vL38vL3vLzB8vL38vL3vLzB8vL38vL3vLzB8vL38vL3vLzB8vL38vL3vLzB8vL38vL3vLzB"),
    (0.22,0.502,0.006,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3vLzB0NDWvLzB8vL32Njd8vL38vL30NDWvLzB8vL32Njd8vL37u708vL3vLzB8vL32Njd8vL3ysrPvb3CvLzB8vL32Njd"),
    (0.27,0.502,0.006,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3vLzBwcHH5ubs8vL38vL3vLzB8vL38vL3vLzB8vL38vL3zs7V8vL38vL3vLzB8vL38vL38vL3z8/VvLzB8vL38vL3"),
    (0.37,0.502,0.01,0.003,"8vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL38vL3vLzBvLzB6+vwwcHH8vL3vLzB8vL36+vwvLzB8vL38vL38vL38vL36+vwvLzB8vL38vL38vL38vL36+vw8vL3vLzB8vL38vL3"),
)

# Actual "LOADING" label from artifact 16752865120 (latest and local-destination).
# The spinner animates; only the static three parts of the word are sampled.
LOADING=(
    (.45,.518,.005,.003,"////////////////////////////ioqO////////j4+T////////9fX1////////////ioqO////09PV////////////ioqO////mJicr6+y+Pj5ioqO////////////////////////////"),
    (.50,.518,.005,.003,"////////////////////////////////////////lpaa////////////////////////ioqO////////////////////ioqOioqO////vb2/srK0ioqO////////////////////////////"),
    (.55,.518,.005,.003,"////////////////////////////////vb2/////////ioqOioqO////vb2/////kZGV////////ioqOvb2/////paWp////////////ioqO////////ioqO////////////////////////"),
)
def files_loading(frame):
    return max(patch_scores(frame,LOADING))<=9

def _neutral_caret(data):
    # The blinking blue insertion caret is not a glyph. Ignore just blue
    # pixels in the field; do not normalize other colors or Browse anchors.
    b=bytearray(data)
    for i in range(0,len(b),3):
        if b[i+2]>b[i]+35 and b[i+2]>b[i+1]+10:
            b[i:i+3]=bytes((242,242,247))
    return b

def patch_scores(frame,reference,caret=False):
    w,h,_,pixels,_=frame
    if (w,h)!=SIZE or len(pixels)!=w*h*4:return [999.0]*len(reference)
    result=[]
    for x,y,dx,dy,encoded in reference:
        expected=base64.b64decode(encoded,validate=True)
        if len(expected)!=108:raise ValueError("bad reference")
        sample=bytearray()
        for oy in OFFSETS:
            for ox in OFFSETS:
                i=4*(round((y+oy*dy)*h)*w+round((x+ox*dx)*w))
                sample.extend(pixels[i:i+3])
        if caret:sample,expected=_neutral_caret(sample),_neutral_caret(expected)
        result.append(sum(abs(a-b) for a,b in zip(sample,expected))/108)
    return result

def browse_location(frame):
    # All six actual anchors: Browse, Locations, icon, both parts of
    # On My iPhone and Recently Deleted. Never accept a mere changed digest.
    scores=patch_scores(frame,BROWSE)
    return ((.36,.328),scores) if max(scores)<=15 else None

# Artifact 16898295539, actual selected row after the native tap.
# Only the three row patches differ from BROWSE. The header, Locations
# and Recently Deleted remain identical: no directory transition yet.
BROWSE_SELECTED=BROWSE[:2]+(
    (0.122,0.328,0.004,0.004,"nb/gnb/gAIj/AIj/nb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gnb/gCYz9AIj/AIj/AIj/nb/g"),
    (0.3,0.328,0.012,0.004,"0dHW0dHW0dHW0dHW0dHW0dHWAAAA0dHWAAAA0dHW0dHW0dHW0dHW0dHWAAAA0dHWAAAA0dHW0dHW0dHWAAAAAAAA0dHW0dHW0dHWAAAAAAAA0dHW0dHW0dHW0dHW0dHW0dHWAAAA0dHW0dHW"),
    (0.45,0.328,0.01,0.004,"0dHW0dHW0dHW0dHW0dHW0dHW0dHW0dHW0dHW0dHW0dHW0dHWAAAAAAAA0dHWAAAA0dHW0dHWAAAA0dHWAAAAAAAAdHR20dHWAAAA0dHW0dHWcXF00dHW0dHW0dHW0dHW0dHW0dHW0dHW0dHW"),
)+BROWSE[-1:]

def browse_selected(frame):
    return max(patch_scores(frame,BROWSE_SELECTED))<=15

def typed_text(frame):
    scores={name:max(patch_scores(frame,refs,caret=True)) for name,refs in
            (("a",TEXT_A),("abc",TEXT_ABC),("",TEXT_EMPTY))}
    matches=[name for name,score in scores.items() if score<=12]
    return matches[0] if len(matches)==1 else None

class StableObservation:
    """Require a continuous true condition on the same live PID and state.
    Repeated cached frames are allowed only while the host observes that PID.
    """
    def __init__(self):self.key=None;self.since=None
    def update(self,now,key,valid,seconds):
        if not valid or not key:
            self.key=None;self.since=None;return False
        if self.key!=key or self.since is None or now<self.since:
            self.key=key;self.since=now
        return now-self.since>=seconds
