import com.cisco.pt.IPAddress;
import com.cisco.pt.impl.IPAddressImpl;
import com.cisco.pt.impl.OptionsManager;
import com.cisco.pt.ipc.IPCFactory;
import com.cisco.pt.ipc.enums.ConnectType;
import com.cisco.pt.ipc.enums.DeviceType;
import com.cisco.pt.ipc.events.TerminalLineEvent;
import com.cisco.pt.ipc.events.TerminalLineEventListener;
import com.cisco.pt.ipc.events.TerminalLineEventRegistry;
import com.cisco.pt.ipc.sim.Device;
import com.cisco.pt.ipc.sim.HostPort;
import com.cisco.pt.ipc.sim.Link;
import com.cisco.pt.ipc.sim.Network;
import com.cisco.pt.ipc.sim.Port;
import com.cisco.pt.ipc.sim.RouterPort;
import com.cisco.pt.ipc.sim.TerminalLine;
import com.cisco.pt.ipc.ui.AppWindow;
import com.cisco.pt.ipc.ui.IPC;
import com.cisco.pt.ipc.ui.LogicalWorkspace;
import com.cisco.pt.ptmp.ConnectionNegotiationProperties;
import com.cisco.pt.ptmp.PacketTracerSession;
import com.cisco.pt.ptmp.impl.PacketTracerSessionFactoryImpl;

import java.util.logging.Level;
import java.util.logging.LogManager;
import java.util.logging.Logger;

public class PtBridge {
    private static final String DEFAULT_HOST = "127.0.0.1";
    private static final int DEFAULT_PORT = 39000;
    private static final String APP_ID = "com.jorge.ptmcp";
    private static final String DEFAULT_IPC_KEY = "pt-mcp-local-key-2026";

    public static void main(String[] args) {
        silenceSdkLogs();
        if (args.length == 0) {
            fail("Uso: PtBridge <comando> [args...]");
            return;
        }

        String host = envOrDefault("PT_HOST", DEFAULT_HOST);
        String envPort = System.getenv("PT_PORT");
        String ipcKey = envOrDefault("PT_APP_SECRET", DEFAULT_IPC_KEY);
        String cmd = args[0];

        PacketTracerSession session = null;
        try {
            ConnectionNegotiationProperties props = OptionsManager.getInstance().getConnectOpts();
            props.setAuthenticationApplication(APP_ID);
            props.setAuthenticationSecret(ipcKey);

            if (envPort != null && !envPort.isEmpty()) {
                session = PacketTracerSessionFactoryImpl.getInstance().openSession(host, Integer.parseInt(envPort), props);
            } else {
                session = openFirstAvailablePort(host, props);
            }
            IPC ipc = new IPCFactory(session).getIPC();

            String result = dispatch(cmd, args, session, ipc);
            System.out.println(result);
        } catch (Exception e) {
            fail(e.getClass().getSimpleName() + ": " + e.getMessage());
        } finally {
            if (session != null) {
                try {
                    session.close();
                } catch (Exception ignored) {
                }
            }
        }
    }

    private static String dispatch(String cmd, String[] args, PacketTracerSession session, IPC ipc) throws Exception {
        switch (cmd) {
            case "ping":
                return handlePing(ipc);
            case "list-devices":
                return handleListDevices(ipc);
            case "get-device-ports":
                requireArgs(args, 2, "get-device-ports <deviceName>");
                return handleGetDevicePorts(ipc, args[1]);
            case "list-links":
                return handleListLinks(ipc);
            case "add-device":
                requireArgs(args, 5, "add-device <deviceType> <model> <x> <y> [newName]");
                return handleAddDevice(ipc, args);
            case "remove-device":
                requireArgs(args, 2, "remove-device <deviceName>");
                return handleRemoveDevice(ipc, args[1]);
            case "add-link":
                requireArgs(args, 6, "add-link <dev1> <port1> <dev2> <port2> <connectType>");
                return handleAddLink(ipc, args);
            case "auto-connect":
                requireArgs(args, 3, "auto-connect <dev1> <dev2>");
                return handleAutoConnect(ipc, args[1], args[2]);
            case "remove-link":
                requireArgs(args, 3, "remove-link <deviceName> <portName>");
                return handleRemoveLink(ipc, args[1], args[2]);
            case "send-cli":
                requireArgs(args, 3, "send-cli <deviceName> <cmd1> [cmd2...]");
                return handleSendCli(session, ipc, args);
            case "set-port-ip":
                requireArgs(args, 5, "set-port-ip <deviceName> <portName> <ip> <mask>");
                return handleSetPortIp(ipc, args[1], args[2], args[3], args[4]);
            case "save-file":
                return handleSaveFile(ipc, args.length > 1 ? args[1] : null);
            default:
                throw new IllegalArgumentException("Comando desconocido: " + cmd);
        }
    }

    private static String handlePing(IPC ipc) {
        Network net = ipc.network();
        return "{\"ok\":true,\"connected\":true,\"deviceCount\":" + net.getDeviceCount()
                + ",\"linkCount\":" + net.getLinkCount() + "}";
    }

    private static String handleListDevices(IPC ipc) {
        Network net = ipc.network();
        int count = net.getDeviceCount();
        StringBuilder sb = new StringBuilder();
        sb.append("{\"ok\":true,\"deviceCount\":").append(count).append(",\"devices\":[");
        for (int i = 0; i < count; i++) {
            Device d = net.getDeviceAt(i);
            if (i > 0) sb.append(",");
            sb.append("{")
              .append("\"name\":").append(q(d.getName())).append(",")
              .append("\"model\":").append(q(d.getModel())).append(",")
              .append("\"type\":").append(q(String.valueOf(d.getType()))).append(",")
              .append("\"power\":").append(d.getPower()).append(",")
              .append("\"portCount\":").append(d.getPortCount())
              .append("}");
        }
        sb.append("]}");
        return sb.toString();
    }

    private static String handleGetDevicePorts(IPC ipc, String deviceName) {
        Device d = requireDevice(ipc, deviceName);
        int count = d.getPortCount();
        StringBuilder sb = new StringBuilder();
        sb.append("{\"ok\":true,\"device\":").append(q(d.getName()))
          .append(",\"portCount\":").append(count).append(",\"ports\":[");
        for (int i = 0; i < count; i++) {
            Port p = d.getPortAt(i);
            if (i > 0) sb.append(",");
            String ip = "";
            String mask = "";
            if (p instanceof RouterPort) {
                RouterPort rp = (RouterPort) p;
                ip = safeIp(rp.getIpAddress());
                mask = safeIp(rp.getSubnetMask());
            } else if (p instanceof HostPort) {
                HostPort hp = (HostPort) p;
                ip = safeIp(hp.getIpAddress());
                mask = safeIp(hp.getSubnetMask());
            }
            sb.append("{")
              .append("\"name\":").append(q(p.getName())).append(",")
              .append("\"mac\":").append(q(String.valueOf(p.getMacAddress()))).append(",")
              .append("\"up\":").append(p.isPortUp()).append(",")
              .append("\"power\":").append(p.isPowerOn()).append(",")
              .append("\"ip\":").append(q(ip)).append(",")
              .append("\"mask\":").append(q(mask)).append(",")
              .append("\"linked\":").append(p.getLink() != null)
              .append("}");
        }
        sb.append("]}");
        return sb.toString();
    }

    private static String handleListLinks(IPC ipc) {
        Network net = ipc.network();
        int count = net.getLinkCount();
        StringBuilder sb = new StringBuilder();
        sb.append("{\"ok\":true,\"linkCount\":").append(count).append(",\"links\":[");
        for (int i = 0; i < count; i++) {
            Link l = net.getLinkAt(i);
            if (i > 0) sb.append(",");
            sb.append("{")
              .append("\"index\":").append(i).append(",")
              .append("\"type\":").append(q(String.valueOf(l.getConnectionType())))
              .append("}");
        }
        sb.append("]}");
        return sb.toString();
    }

    private static String handleAddDevice(IPC ipc, String[] args) {
        DeviceType dtype = DeviceType.valueOf(args[1].toUpperCase());
        String model = args[2];
        double x = Double.parseDouble(args[3]);
        double y = Double.parseDouble(args[4]);
        String newName = args.length > 5 ? args[5] : null;

        LogicalWorkspace lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
        String createdName = lw.addDevice(dtype, model, x, y);
        if (createdName == null || createdName.isEmpty()) {
            throw new IllegalStateException("Packet Tracer no pudo crear el dispositivo (" + dtype + ", " + model + ")");
        }
        if (newName != null && !newName.isEmpty()) {
            Device d = ipc.network().getDevice(createdName);
            if (d != null) {
                d.setName(newName);
                createdName = d.getName();
            }
        }
        return "{\"ok\":true,\"name\":" + q(createdName) + ",\"type\":" + q(dtype.name()) + ",\"model\":" + q(model) + "}";
    }

    private static String handleRemoveDevice(IPC ipc, String deviceName) {
        LogicalWorkspace lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
        boolean removed = lw.removeDevice(deviceName);
        return "{\"ok\":" + removed + ",\"removed\":" + removed + ",\"device\":" + q(deviceName) + "}";
    }

    private static String handleAddLink(IPC ipc, String[] args) {
        String dev1 = args[1];
        String port1 = args[2];
        String dev2 = args[3];
        String port2 = args[4];
        ConnectType ctype = ConnectType.valueOf(args[5].toUpperCase());

        LogicalWorkspace lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
        boolean ok = lw.createLink(dev1, port1, dev2, port2, ctype);
        return "{\"ok\":" + ok + ",\"created\":" + ok + ",\"type\":" + q(ctype.name()) + "}";
    }

    private static String handleAutoConnect(IPC ipc, String dev1, String dev2) {
        LogicalWorkspace lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
        lw.autoConnectDevices(dev1, dev2);
        return "{\"ok\":true,\"dev1\":" + q(dev1) + ",\"dev2\":" + q(dev2) + "}";
    }

    private static String handleRemoveLink(IPC ipc, String deviceName, String portName) {
        LogicalWorkspace lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
        boolean deleted = lw.deleteLink(deviceName, portName);
        return "{\"ok\":" + deleted + ",\"deleted\":" + deleted + "}";
    }

    private static String handleSendCli(PacketTracerSession session, IPC ipc, String[] args) throws Exception {
        String deviceName = args[1];
        Device d = requireDevice(ipc, deviceName);
        TerminalLine tl = d.getCommandLine();
        if (tl == null) {
            throw new IllegalStateException("El dispositivo no tiene TerminalLine: " + deviceName);
        }

        StringBuilder outputBuf = new StringBuilder();
        TerminalLineEventRegistry registry = session.getEventManager().getTerminalLineEvents();
        TerminalLineEventListener listener = new TerminalLineEventListener() {
            @Override
            public void handleEvent(TerminalLineEvent event) {
                if (event instanceof TerminalLineEvent.OutputWritten) {
                    TerminalLineEvent.OutputWritten ow = (TerminalLineEvent.OutputWritten) event;
                    if (ow.newOutput != null) {
                        synchronized (outputBuf) {
                            outputBuf.append(ow.newOutput);
                        }
                    }
                }
            }
        };

        registry.addListener(listener, tl);
        try {
            for (int i = 2; i < args.length; i++) {
                tl.enterCommand(args[i]);
                Thread.sleep(150);
            }
            Thread.sleep(250);
        } finally {
            try {
                registry.removeListener(listener, tl);
            } catch (Exception ignored) {
            }
        }

        String captured;
        synchronized (outputBuf) {
            captured = outputBuf.toString();
        }
        return "{\"ok\":true,\"device\":" + q(d.getName())
                + ",\"prompt\":" + q(tl.getPrompt())
                + ",\"mode\":" + q(tl.getMode())
                + ",\"output\":" + q(captured) + "}";
    }

    private static String handleSetPortIp(IPC ipc, String deviceName, String portName, String ipStr, String maskStr) {
        Device d = requireDevice(ipc, deviceName);
        Port p = d.getPort(portName);
        if (p == null) {
            throw new IllegalArgumentException("Puerto no encontrado: " + portName + " en " + deviceName);
        }
        IPAddress ip = new IPAddressImpl(ipStr);
        IPAddress mask = new IPAddressImpl(maskStr);
        if (p instanceof RouterPort) {
            ((RouterPort) p).setIpSubnetMask(ip, mask);
        } else if (p instanceof HostPort) {
            ((HostPort) p).setIpSubnetMask(ip, mask);
        } else {
            throw new IllegalStateException("El puerto " + portName + " no soporta asignacion directa de IP");
        }
        return "{\"ok\":true,\"device\":" + q(d.getName()) + ",\"port\":" + q(portName)
                + ",\"ip\":" + q(ipStr) + ",\"mask\":" + q(maskStr) + "}";
    }

    private static String handleSaveFile(IPC ipc, String path) {
        AppWindow win = ipc.appWindow();
        if (path != null && !path.isEmpty()) {
            win.fileSaveAsNoPrompt(path, true);
            return "{\"ok\":true,\"savedTo\":" + q(path) + "}";
        }
        boolean saved = win.fileSave();
        return "{\"ok\":" + saved + ",\"saved\":" + saved + "}";
    }

    private static Device requireDevice(IPC ipc, String name) {
        Device d = ipc.network().getDevice(name);
        if (d == null) {
            throw new IllegalArgumentException("Dispositivo no encontrado: " + name);
        }
        return d;
    }

    private static void requireArgs(String[] args, int min, String usage) {
        if (args.length < min) {
            throw new IllegalArgumentException("Argumentos insuficientes. Uso: " + usage);
        }
    }

    private static String safeIp(IPAddress ip) {
        return ip == null ? "" : String.valueOf(ip);
    }

    private static PacketTracerSession openFirstAvailablePort(String host, ConnectionNegotiationProperties props) throws Exception {
        int[] candidates = {39000, 39001, 39002, 39003, 39004, 39005};
        for (int p : candidates) {
            try (java.net.Socket probe = new java.net.Socket()) {
                probe.connect(new java.net.InetSocketAddress(host, p), 150);
                return PacketTracerSessionFactoryImpl.getInstance().openSession(host, p, props);
            } catch (java.io.IOException ignored) {
            }
        }
        return PacketTracerSessionFactoryImpl.getInstance().openSession(host, DEFAULT_PORT, props);
    }

    private static String envOrDefault(String key, String def) {
        String val = System.getenv(key);
        return (val != null && !val.isEmpty()) ? val : def;
    }

    private static void silenceSdkLogs() {
        LogManager.getLogManager().reset();
        Logger root = Logger.getLogger("");
        root.setLevel(Level.OFF);
    }

    private static void fail(String msg) {
        System.out.println("{\"ok\":false,\"error\":" + q(msg) + "}");
        System.exit(1);
    }

    private static String q(String s) {
        if (s == null) return "\"\"";
        return "\"" + s.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\t", "\\t")
                .replace("\r", "\\r")
                .replace("\n", "\\n") + "\"";
    }
}
