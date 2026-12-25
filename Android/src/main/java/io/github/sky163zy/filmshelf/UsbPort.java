package io.github.sky163zy.filmshelf;

import android.hardware.usb.*;
import java.io.IOException;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicLong;

/** One physical attachment, invalidated on detach, rescan or Activity destruction. */
public final class UsbPort {
    static final int FUJI = 0x04cb;
    private final UsbManager manager;
    private final UsbDevice device;
    private final AtomicLong epoch;
    private final long generation;
    private UsbDeviceConnection connection;
    private UsbInterface claimed;
    private UsbEndpoint in, out;
    private final byte[] block = new byte[16384];

    UsbPort(UsbManager manager, UsbDevice device, AtomicLong epoch, long generation) {
        this.manager = manager;
        this.device = device;
        this.epoch = epoch;
        this.generation = generation;
    }

    boolean current() {
        if (epoch.get() != generation || !manager.hasPermission(device)) return false;
        int count = 0;
        for (UsbDevice d : manager.getDeviceList().values()) {
            if (d.getVendorId() != FUJI) continue;
            if (d.getDeviceId() != device.getDeviceId() || d.getProductId() != device.getProductId()) return false;
            count++;
        }
        return count == 1;
    }

    public void claim() throws IOException {
        if (!current() || connection != null) throw new IOException("Device changed");
        for (int i = 0; i < device.getInterfaceCount(); i++) {
            UsbInterface iface = device.getInterface(i);
            if (iface.getInterfaceClass() != UsbConstants.USB_CLASS_STILL_IMAGE) continue;
            in = out = null;
            for (int e = 0; e < iface.getEndpointCount(); e++) {
                UsbEndpoint ep = iface.getEndpoint(e);
                if (ep.getType() != UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
                if (ep.getDirection() == UsbConstants.USB_DIR_IN) in = ep;
                else out = ep;
            }
            if (in == null || out == null) continue;
            connection = manager.openDevice(device);
            if (connection == null || !connection.claimInterface(iface, false)) {
                release();
                throw new IOException("USB interface unavailable");
            }
            claimed = iface;
            return;
        }
        throw new IOException("No USB imaging interface");
    }

    public byte[] receive() throws IOException {
        if (epoch.get() != generation) throw new IOException("Disconnected");
        int size = connection.bulkTransfer(in, block, block.length, 15000);
        if (size <= 0) throw new IOException("No USB data");
        return Arrays.copyOf(block, size);
    }

    public void transmit(byte[] data) throws IOException {
        if (!current()) throw new IOException("Disconnected");
        int packet = out.getMaxPacketSize();
        if (packet <= 0 || block.length % packet != 0) throw new IOException("Invalid packet size");
        for (int offset = 0; offset < data.length; offset += block.length) {
            int n = Math.min(block.length, data.length - offset);
            if (epoch.get() != generation || connection.bulkTransfer(out, data, offset, n, 15000) != n)
                throw new IOException("Short USB transfer");
        }
        if (data.length % packet == 0 && connection.bulkTransfer(out, new byte[0], 0, 5000) != 0)
            throw new IOException("Missing USB terminator");
    }

    public void release() {
        try {
            if (connection != null && claimed != null) connection.releaseInterface(claimed);
        } finally {
            if (connection != null) connection.close();
            connection = null;
            claimed = null;
        }
    }
}
