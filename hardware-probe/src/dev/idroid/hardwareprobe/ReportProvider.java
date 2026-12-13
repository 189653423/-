package dev.idroid.hardwareprobe;
import android.content.*;
import android.database.*;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
public final class ReportProvider extends ContentProvider {
    public boolean onCreate(){return true;}
    private File file(Uri u) throws FileNotFoundException{
        if(!ProbeActivity.REPORT.equals(u))throw new FileNotFoundException("unknown report");
        return new File(getContext().getFilesDir(),ProbeActivity.FILE);
    }
    @Override public String getType(Uri u){return "application/json";}
    @Override public ParcelFileDescriptor openFile(Uri u,String mode)throws FileNotFoundException{
        if(!"r".equals(mode))throw new FileNotFoundException("read only");
        return ParcelFileDescriptor.open(file(u),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Cursor query(Uri u,String[] p,String s,String[] a,String sort){
        if(p==null)p=new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE};
        MatrixCursor c=new MatrixCursor(p);
        try{File f=file(u);Object[] row=new Object[p.length];
            for(int i=0;i<p.length;i++){
                if(OpenableColumns.DISPLAY_NAME.equals(p[i]))row[i]=f.getName();
                if(OpenableColumns.SIZE.equals(p[i]))row[i]=f.length();
            }
            c.addRow(row);
        }catch(FileNotFoundException e){}
        return c;
    }
    public Uri insert(Uri u,ContentValues v){throw new UnsupportedOperationException();}
    public int update(Uri u,ContentValues v,String s,String[] a){throw new UnsupportedOperationException();}
    public int delete(Uri u,String s,String[] a){throw new UnsupportedOperationException();}
}
