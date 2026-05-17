# WiFi 学习笔记 —— 基于 TXW81x AI 打印机项目

本文档面向没有 WiFi 开发经验的嵌入式工程师，结合本项目（TXW81x 热敏打印机）的实际代码，从概念到实现，系统讲解嵌入式 WiFi 开发的核心知识。

---

## 目录

1. [项目概览](#1-项目概览)
2. [WiFi 基础概念](#2-wifi-基础概念)
3. [TCP/IP 协议栈基础](#3-tcpip-协议栈基础)
4. [TXW81x WiFi 软件架构](#4-txw81x-wifi-软件架构)
5. [WiFi 配置参数详解](#5-wifi-配置参数详解)
6. [WiFi 工作流程：从开机到通信](#6-wifi-工作流程从开机到通信)
7. [实战：TCP 图片上传](#7-实战tcp-图片上传)
8. [构建与烧录](#8-构建与烧录)
9. [关键文件索引](#9-关键文件索引)

---

## 1. 项目概览

本项目是一个 **AI 热敏打印机**，基于泰芯 TXW81x MCU + 热敏打印头 + ST7789 LCD 屏幕。

WiFi 在项目中的角色：**PC 通过 WiFi 将图片发送到打印机，打印机接收后打印出来。**

```
PC (upload_image.py) ──WiFi/TCP──▶ 打印机 (TXW81x) ──SPI──▶ 热敏打印头
```

核心通信链路：

- **WiFi 层**：TXW81x 内置 2.4GHz WiFi 模块，支持 802.11 b/g/n
- **TCP/IP 层**：lwIP 轻量级协议栈
- **应用层**：自定义二进制协议，TCP 端口 8888

---

## 2. WiFi 基础概念

### 2.1 WiFi 到底是什么？

WiFi 是 **IEEE 802.11 标准** 的俗称，工作在 **2.4GHz 或 5GHz** 的 ISM 频段。嵌入式 WiFi 芯片本质上是一颗 **无线电收发器 + 基带处理器 + MAC 层引擎**。

在嵌入式开发中，WiFi 的工作可以简化为两层理解：

| 层级 | 类比 | 本项目中对应 |
|------|------|-------------|
| **802.11 层** (物理+MAC) | 收音机：调频、发射功率、速率 | TXW81x 硬件 + `lmac`/`umac` 固件 |
| **TCP/IP 层** | 邮政系统：地址、信封、可靠性 | `lwIP` 协议栈 |

### 2.2 频段与信道

TXW81x 只支持 **2.4GHz**，这是嵌入式 WiFi 最常见的频段。

2.4GHz 频段被划分为 **14 个信道**（中国可用 1-13）：

```
信道 1:  2412 MHz
信道 6:  2437 MHz  ← 常用
信道 11: 2462 MHz  ← 常用
信道 13: 2472 MHz
```

项目中的信道配置在 [project_config.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/project_config.h#L184)：

```c
#define WIFI_ACS_CHAN_LISTS  0x03FF  // bit 0~11 → 信道 1~12 全部扫描
#define WIFI_ACS_SCAN_TIME   150      // 每个信道扫描 150ms
```

### 2.3 AP 与 STA 两种模式

嵌入式 WiFi 最核心的概念就是 **两种工作模式**：

| 模式 | 全称 | 角色 | 比喻 |
|------|------|------|------|
| **AP** | Access Point | 热点/基站 | 路由器 |
| **STA** | Station | 终端/客户端 | 手机连 WiFi |

本项目同时使用两种模式：

- **AP 模式**：打印机开机默认开启热点 `HG-WIFI_XXXXXX`，用户手机连上后通过网页 `http://192.168.1.1` 配置目标路由器
- **STA 模式**：配置完成后，打印机切换到 STA 模式连接目标路由器，获取 IP，等待 PC 发送图片

代码中的定义在 [syscfg.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/syscfg.h#L8-L14)：

```c
enum WIFI_WORK_MODE {
    WIFI_MODE_NONE = 0,
    WIFI_MODE_STA,    // 客户端模式
    WIFI_MODE_AP,     // 热点模式
    WIFI_MODE_APSTA,  // 混合模式（同时做 AP 和 STA）
    WIFI_MODE_P2P,    // 点对点
};
```

### 2.4 WiFi 安全与加密

WiFi 连接分以下几种安全类型：

| 类型 | 说明 | 本项目使用场景 |
|------|------|---------------|
| `WPA_KEY_MGMT_NONE` | 开放网络，无密码 | 测试用 |
| `WPA_KEY_MGMT_PSK` | WPA/WPA2 预共享密钥，最常见的家用 WiFi | 手机热点、家庭路由 |
| `WPA_KEY_MGMT_SAE` | WPA3-SAE，更安全的加密 | 新设备 |
| `WPA_KEY_MGMT_PSK_SHA256` | WPA2 with SHA256 | 部分企业网络 |

项目中实现了安全重试机制：如果 SHA256 失败，会依次尝试 MIXED 和 SAE 认证（见 [main.c:403-413](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c#L403)）。

### 2.5 WiFi 连接流程

STA 模式下连接一个 AP 的标准流程：

```
1. 扫描 (Scan)
   广播 Probe Request → 接收 AP 的 Probe Response / Beacon
   ↓
2. 认证 (Authentication)
   交换认证帧
   ↓
3. 关联 (Association)
   协商速率、能力
   ↓
4. 四次握手 (4-Way Handshake)
   EAPOL 密钥交换，验证密码
   ↓
5. DHCP
   获取 IP 地址
   ↓
6. 连接完成 ✓
```

从项目的 debug code 可以清楚看到这个流程（[main.c:362-380](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c#L362)）：

```c
#define APP_WIFI_DBG_BSS_FOUND      32  // 扫描到目标 AP
#define APP_WIFI_DBG_CONNECT_START  31  // 开始连接
#define APP_WIFI_DBG_LINK_UP        40  // 链路建立
#define APP_WIFI_DBG_DHCP_OK        50  // DHCP 完成，可以通信
```

硬件验证通过的 log 就是 **32 → 40 → 50**。

---

## 3. TCP/IP 协议栈基础

### 3.1 什么是 TCP/IP 协议栈

WiFi 只负责"把数据包从 A 传到 B 的无线电层面"。你还需要 TCP/IP 协议栈来处理：

- **IP 层**：寻址（IP 地址）、分包重组
- **TCP 层**：可靠传输（确认重传、流量控制、拥塞控制）
- **Socket 层**：给应用程序用的编程接口

在嵌入式系统中，最常用的协议栈是 **lwIP**（Lightweight IP），专为资源受限设备设计。

### 3.2 lwIP 简介

lwIP 是本项目使用的 TCP/IP 协议栈，代码位于 `sdk/lib/net/lwip/`。

关键特性：

- **内存占用小**：最小配置只需几十 KB RAM
- **支持 TCP/UDP/IPv4/IPv6/DHCP/DNS**
- **提供 BSD Socket API**：嵌入式开发中可以用 `socket()`、`bind()`、`listen()`、`accept()` 等熟悉的接口

### 3.3 TCP vs UDP

| | TCP | UDP |
|------|-----|-----|
| 连接 | 面向连接（三次握手） | 无连接 |
| 可靠性 | 保证送达、顺序 | 不保证 |
| 速度 | 较慢 | 较快 |
| 适用场景 | 文件传输、图片上传 | 视频流、实时数据 |

本项目打印图片要求数据完整无误，所以用 **TCP**。

### 3.4 IP 地址与 DHCP

设备连上 WiFi 后需要有 IP 地址才能通信。获取 IP 的方式：

- **静态 IP**：手动指定（本项目 AP 模式：`192.168.1.1`）
- **DHCP**：自动从路由器获取（本项目 STA 模式）

项目中的 IP 配置（[project_config.h:532-536](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/project_config.h#L532)）：

```c
#define IP_ADDR_DEFAULT      0x0101A8C0  // 192.168.1.1
#define NET_MASK_DEFAULT     0x00FFFFFF  // 255.255.255.0
#define GW_IP_DEFAULT        0x0101A8C0  // 192.168.1.1
#define DHCP_START_IP_DEFAULT 0x6401A8C0 // 192.168.1.100
#define DHCP_END_IP_DEFAULT  0xFE01A8C0 // 192.168.1.254
```

> **小技巧**：`192.168.1.1` 写成 `0x0101A8C0` 是因为 little-endian。
> 192.168.1.1 → 各字节 192(0xC0), 168(0xA8), 1(0x01), 1(0x01)
> little-endian 下最低字节在前：0x01, 0x01, 0xA8, 0xC0 → `0x0101A8C0`

### 3.5 Socket 编程模型

lwIP 提供了标准的 BSD Socket API，本项目 TCP 服务器的创建流程：

```c
// 1. 创建 socket
int fd = socket(AF_INET, SOCK_STREAM, 0);

// 2. 绑定端口
struct sockaddr_in addr;
addr.sin_family = AF_INET;
addr.sin_port = htons(8888);        // 监听 8888 端口
addr.sin_addr.s_addr = INADDR_ANY;  // 接受任何 IP 的连接
bind(fd, (struct sockaddr*)&addr, sizeof(addr));

// 3. 开始监听
listen(fd, 2);  // 最多 2 个排队连接

// 4. 接受连接（阻塞或事件驱动）
int client = accept(fd, ...);

// 5. 收发数据
recv(client, buf, len, 0);
send(client, "OK\n", 3, 0);

// 6. 关闭
closesocket(client);
```

这就是[printer_upload.c](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/printer/printer_upload.c) 的核心逻辑。

---

## 4. TXW81x WiFi 软件架构

### 4.1 分层架构

```
┌──────────────────────────────────┐
│  Application (main.c)            │  ← 状态机、UI、按键
├──────────────────────────────────┤
│  printer_upload.c                │  ← TCP 服务器
├──────────────────────────────────┤
│  lwIP Socket API                 │  ← socket/bind/listen/accept
├──────────────────────────────────┤
│  lwIP Core (TCP/IP/DHCP/DNS)     │  ← 协议栈核心
├──────────────────────────────────┤
│  wifi_dev.c (netdev)             │  ← 网络设备抽象
├──────────────────────────────────┤
│  wifi_mgr (umac)                 │  ← 上层 MAC 管理
├──────────────────────────────────┤
│  lmac (ieee80211)                │  ← 下层 MAC + 硬件抽象
├──────────────────────────────────┤
│  TXW81x WiFi Hardware            │  ← 射频、基带、寄存器
└──────────────────────────────────┘
```

### 4.2 关键层解读

**lmac（Lower MAC）**：SDK 底层库，处理 802.11 帧的收发、扫描、认证等硬件相关操作。对应用层几乎不可见。

**umac（Upper MAC）/ wifi_mgr**：上层 MAC 管理，提供 `ieee80211_*` 系列 API：

```c
ieee80211_scan()          // 扫描 WiFi
ieee80211_get_bsslist()   // 获取扫描结果
ieee80211_iface_start()   // 启动网络接口
ieee80211_iface_stop()    // 停止网络接口
ieee80211_conf_get_mac()  // 获取 MAC 地址
```

**wifi_dev**：将 WiFi 封装成 lwIP 认识的标准 `netdev`（网络设备）。核心是三个回调：

- `wifi_dev_open()` — 启动接口
- `wifi_dev_send()` — 发送数据包
- `sys_wifi_recv()` — 接收数据包（中断上下文回调）

**lwIP**：标准的 TCP/IP 协议栈。当 `wifi_dev_send()` 被调用时，数据从 lwIP 流入 WiFi 硬件发送；当 WiFi 收到数据时，通过 `sys_wifi_recv()` 回调注入 lwIP。

**eloop**：事件循环，类似 libuv/reactor 模式。用于异步处理 TCP 连接，避免阻塞主循环。

### 4.3 主程序中的 WiFi 初始化

[main.c:2425-2501](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c#L2425) 的 `app_network_init()`：

```c
__init static void app_network_init()
{
    eloop_init();  // 初始化事件循环
    os_task_create("eloop_run", user_eloop_run, ...);  // 启动 eloop 线程

    if (sys_cfgs.wifi_mode == WIFI_MODE_AP) {
        sys_dhcpd_start();  // AP 模式启动 DHCP 服务器
    }

    ota_Tcp_Server();  // OTA 升级服务

    #if PRINTER_EN
        printer_upload_server_init();  // 启动 TCP 图片接收服务器（端口 8888）
    #endif
}
```

---

## 5. WiFi 配置参数详解

### 5.1 射频参数

```c
#define WIFI_RF_PWR_LEVEL      1   // 发射功率档位（0=高, 1=中, 2=低, 10=大电流）
#define WIFI_TX_MAX_POWER      7   // 最大发射功率（0~7 档）
#define WIFI_TX_MAX_RETRY      7   // 最大重传次数（1~31）
#define WIFI_RTS_THRESHOLD     1600 // RTS 阈值（2304=禁用 RTS）
```

**RTS/CTS**：Request To Send / Clear To Send，是一种避免信号碰撞的机制。当数据包大于 RTS 阈值时，先发 RTS 帧预约信道。阈值设为 2304（最大帧长）意味着几乎不用 RTS。

### 5.2 速率控制

```c
#define WIFI_TX_SUPP_RATE  0x0FFFFF  // 支持的速率 bitmap
```

每个 bit 对应一种物理层速率：

```
bit 0-3:  DSSS   1/2/5.5/11 Mbps     (802.11b)
bit 4-11: OFDM   6/9/12/18/24/36/48/54 Mbps  (802.11g)
bit 12-19: HT MCS0~MCS7              (802.11n)
```

`0x0FFFFF` 表示全部支持，系统会自动选择最优速率。

### 5.3 省电相关

```c
#define WIFI_PREVENT_PS_MODE_EN  1  // 阻止 STA 进入省电模式
```

**PS (Power Save) 模式**：为了省电，WiFi STA 可以周期性睡眠。AP 会缓存发给睡眠 STA 的数据。对本项目来说，打印机需要随时接收图片，所以**禁止 STA 进入省电模式**以确保实时响应。

### 5.4 lwIP 内存配置

在 [sys_config.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/sys_config.h) 中：

```c
#define MEM_SIZE             80*1024     // lwIP 堆内存 80KB
#define MEMP_NUM_PBUF        40          // packet buffer 数量
#define MEMP_NUM_TCP_PCB     16          // TCP 控制块数量
#define MEMP_NUM_TCP_SEG     320         // TCP 分段数量
#define TCP_SND_BUF          (40*TCP_MSS) // TCP 发送缓冲区
#define TCP_WND              (40*TCP_MSS) // TCP 接收窗口

#define WIFI_RX_BUFF_SIZE    (17*1024)   // WiFi 接收缓冲 17KB
#define SKB_POOL_SIZE        (30*1024)   // socket buffer 池 30KB
```

这些参数决定了设备能同时处理多少个 TCP 连接、能处理多大的数据包。内存给得太少会丢包，太多会浪费 RAM。

---

## 6. WiFi 工作流程：从开机到通信

### 6.1 启动流程

```
开机
 │
 ├─ hardware_init()
 │   ├─ 初始化 GPIO、LCD、按键
 │   ├─ 初始化 WiFi 协议栈 (lmac + umac)
 │   └─ app_network_init()
 │       ├─ eloop_init()              ← 事件循环
 │       ├─ sys_dhcpd_start()         ← AP 模式 DHCP 服务器
 │       └─ printer_upload_server_init() ← TCP 服务器
 │
 └─ app_wifi_sync_initial_state()
     ├─ 检查 sys_cfgs.wifi_mode
     ├─ AP 模式 → STATE_WIFI_CONFIG → 显示 AP 信息
     └─ STA 模式 + 已保存配置 → 开始连接
```

### 6.2 WiFi 状态机（应用层）

项目有两层状态机叠加：

**WiFi UI 状态**（[main.c:301-308](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c#L301)）：

```
HOME → NO_SAVED → AP_MODE → SCANNING → CONNECTING → CONNECTED / FAILED
```

**打印机业务状态**（[main.c:317](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c#L317)）：

```
WIFI_CONFIG → WIFI_CONNECTING → READY → WAITING_FOR_IMAGE → ...
```

### 6.3 事件驱动机制

WiFi 底层事件通过 `sys_wifi_event()` 回调上报（[main.c:1507](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c#L1507)）：

```c
int32 sys_wifi_event(uint8 ifidx, uint16 evt, uint32 param1, uint32 param2)
{
    switch (evt) {
        case IEEE80211_EVENT_CONNECTED:    // 链路建立
            sys_status.wifi_connected = 1;
            lwip_netif_set_dhcp2("w0", 1); // 启动 DHCP
            app_wifi_note_link_up();
            break;

        case IEEE80211_EVENT_DISCONNECTED: // 断开连接
            sys_status.wifi_connected = 0;
            app_wifi_note_link_down();
            break;

        case IEEE80211_EVENT_NEW_BSS:      // 扫描到目标 AP
            app_wifi_note_bss_found();
            break;

        case IEEE80211_EVENT_CONNECT_FAIL: // 连接失败
            app_wifi_note_connect_fail(...);
            break;

        case IEEE80211_EVENT_WRONG_KEY:    // 密码错误
            app_wifi_note_connect_fail(APP_WIFI_DBG_WRONG_KEY);
            break;
    }
}
```

事件的流转形成了调试码 **32 → 40 → 50**：

```
EVENT_NEW_BSS       → debug code 32 (找到目标)
EVENT_CONNECTED     → debug code 40 (链路接通)
DHCP done callback  → debug code 50 (获取 IP)
```

### 6.4 DHCP 流程

```c
// STA 连接成功后，触发 DHCP
if (sys_cfgs.dhcpc_en) {
    sys_status.dhcpc_done = 0;
    lwip_netif_set_dhcp2("w0", 1);  // 在 w0 接口启动 DHCP 客户端
}

// DHCP 成功回调
static void app_wifi_note_dhcp_done(void) {
    app_wifi_set_debug_code(APP_WIFI_DBG_DHCP_OK);  // 50
    app_wifi_set_state(APP_WIFI_STATE_CONNECTED);
    app_printer_set_state(APP_PRINTER_STATE_READY);  // 可以接收图片了
}
```

---

## 7. 实战：TCP 图片上传

### 7.1 自定义二进制协议

PC 端用 Python 脚本 `upload_image.py` 发送图片，协议设计（[printer_upload.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/printer/printer_upload.h)）：

```
Offset  Size  Field
0       4     Magic: 0x000155AA (uint32 LE)
4       2     Width:  384
6       2     Height: 512
8       1     Format: 0x00 = 8-bit grayscale
9       4     Payload length: 196608
13      196608  Raw grayscale pixels
196621  4     XOR checksum
Total:  196625 bytes
```

协议设计要点：

- **Magic Number**：标识这是一个合法的打印机上传请求，防止偶然数据触发
- **尺寸校验**：宽度/高度必须精确匹配 384×512，否则拒绝
- **格式字段**：留了扩展空间，以后可以支持 RGB 等其他格式
- **XOR 校验**：简单的错误检测，防止传输过程中数据损坏

### 7.2 TCP 服务器实现（printer_upload.c）

[printer_upload.c](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/printer/printer_upload.c) 只有 173 行，是学习嵌入式 TCP 服务端的绝佳范本。

**初始化**：

```c
void printer_upload_server_init(void)
{
    // 1. 清空 PSRAM 缓冲区，重置状态
    os_memset(printer_upload_buf, 0, sizeof(printer_upload_buf));

    // 2. 创建 TCP socket 并绑定端口 8888
    fd = creat_tcp_socket(PRINTER_UPLOAD_PORT);

    // 3. 开始监听
    listen(fd, 2);

    // 4. 注册到 eloop：当 fd 可读时（有客户端连接），调用 printer_upload_accept
    eloop_add_fd(fd, EVENT_READ, EVENT_F_ENABLED, printer_upload_accept, (void *)fd);
}
```

**事件驱动 vs 阻塞模式**：

嵌入式系统不能像 PC 程序那样用 `while(1) { accept(); }` 阻塞主循环。这里使用 **eloop 事件驱动** 模式：

- `eloop_add_fd()` 注册一个文件描述符和回调
- 当有新连接到来时，eloop 自动调用 `printer_upload_accept()`
- 每个客户端连接创建一个独立任务处理，不阻塞 accept

**客户端处理**（[printer_upload.c:52-135](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/printer/printer_upload.c#L52)）：

```c
static void printer_upload_handle_client(void *arg)
{
    int32 client_fd = (int32)arg;

    // 步骤 1：读取协议头（17 字节）
    upload_read_exact(client_fd, &hdr, sizeof(hdr));

    // 步骤 2：逐项校验
    if (hdr.magic != PRINTER_UPLOAD_MAGIC)    → STATE_BAD_MAGIC
    if (hdr.width != 384 || hdr.height != 512) → STATE_BAD_SIZE
    if (hdr.format != PRINTER_UPLOAD_FMT_GRAY8) → STATE_BAD_FORMAT
    if (hdr.payload_len != sizeof(printer_upload_buf)) → STATE_BAD_SIZE

    // 步骤 3：读取图像数据（196608 字节）
    upload_read_exact(client_fd, printer_upload_buf, hdr.payload_len);

    // 步骤 4：读取并验证 XOR 校验和
    upload_read_exact(client_fd, &checksum_remote, 4);
    checksum_local = upload_checksum_xor(printer_upload_buf, hdr.payload_len);
    if (checksum_local != checksum_remote) → STATE_BAD_CHECKSUM

    // 步骤 5：成功
    printer_upload_state_info = PRINTER_UPLOAD_STATE_COMPLETE;
    printer_upload_image_ready = 1;
    send(client_fd, "OK\n", 3, 0);
    closesocket(client_fd);
}
```

**图片缓冲区的内存布局**（[printer_upload.h:36-37](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/printer/printer_upload.h#L36)）：

```c
uint8_t printer_upload_buf[384 * 512]
    __attribute__((aligned(4), section(".psram.src")));
```

- `384*512 = 196608 字节 ≈ 192 KB`
- 放在 `.psram.src` 段，即 **外部 PSRAM**，而非内部 SRAM
- 这是因为 TXW81x 的内部 SRAM 有限，大缓冲区必须放在 PSRAM 中

### 7.3 状态机联动

TCP 接收状态与打印机主状态机的联动（[main.c:~1290](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c#L1290)）：

```c
// main_loop() 轮询：
if (printer_state == WAITING_FOR_IMAGE) {
    if (printer_upload_state_info == PRINTER_UPLOAD_STATE_RECEIVING)
        app_printer_set_state(IMAGE_RECEIVING);   // 开始接收
}
if (printer_state == IMAGE_RECEIVING) {
    if (printer_upload_state_info == PRINTER_UPLOAD_STATE_COMPLETE)
        app_printer_set_state(IMAGE_READY);       // 接收完成，等待打印
    else if (printer_upload_state_info >= BAD_MAGIC)
        app_printer_set_state(NET_ERROR);         // 传输错误
}
```

---

## 8. 构建与烧录

### 8.1 构建命令

```powershell
cd D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\project
& 'D:\C-Sky\CDK\cdk-make.exe' /w 'fpv_app_umac4.cdkws' /c FLASH /d build /p fpv_app_umac4 /v
```

工具链：CSKY `csky-elfabiv2-gcc`（平头哥 CDK）

### 8.2 产物

```
project\txw81x_fpv.bin        ← 主固件（约 1.98 MB）
project\APP.bin               ← APP 分区
project\program.bin           ← 编程文件
project\txw81x_fpv_v2.5.4.7-41396_app-0_*.bin  ← 带版本号的完整包
```

### 8.3 验证 WiFi 是否工作

硬件确认流程：

1. 烧录固件，开机
2. 看串口日志：`wifi pre-scan: ifidx=...`
3. 手机搜索到 `HG-WIFI_XXXXXX` 热点 → AP 模式 OK
4. 手机连接热点，浏览器打开 `http://192.168.1.1` → Web 配置页 OK
5. 配置 STA SSID/密码，保存，重启
6. 串口日志出现 **32 → 40 → 50** → WiFi 连接成功
7. 用 `upload_image.py --host <IP> test.png` 发送测试图片

---

## 9. 关键文件索引

### 概念入门必读

| 文件 | 内容 |
|------|------|
| [AI_PRINTER_CODEX_HANDOFF.md](AI_PRINTER_CODEX_HANDOFF.md) | 项目交接文档，架构总览 |
| [WIFI_FEATURE_CLAUDE_CODE_GUIDE.md](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/WIFI_FEATURE_CLAUDE_CODE_GUIDE.md) | WiFi 功能实现契约，含完整的状态机设计 |

### WiFi 协议栈源码

| 文件 | 角色 |
|------|------|
| [sdk/lib/net/wifi/wifi_dev.c](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/lib/net/wifi/wifi_dev.c) | WiFi 网络设备驱动，lwIP 与硬件的桥梁 |
| [sdk/include/lib/umac/wifi_mgr.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/include/lib/umac/wifi_mgr.h) | WiFi 管理层接口 |
| [sdk/include/lib/umac/wifi_cfg.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/include/lib/umac/wifi_cfg.h) | WiFi 配置 API |
| [sdk/lib/net/lwip/](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/lib/net/lwip/) | lwIP 协议栈源码 |

### 应用层核心文件

| 文件 | 角色 |
|------|------|
| [project/main.c](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/main.c) | 主程序：WiFi 状态机、事件处理、按键逻辑 |
| [project/syscfg.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/syscfg.h) | 系统配置结构体（含 WiFi 配置持久化数据） |
| [project/sys_config.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/sys_config.h) | lwIP/WiFi 底层参数配置 |
| [project/project_config.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/project_config.h) | 项目级 WiFi 参数（功率、速率、信道等） |
| [sdk/app/printer/printer_upload.c](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/printer/printer_upload.c) | TCP 图片上传服务器 |
| [sdk/app/printer/printer_upload.h](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/printer/printer_upload.h) | 上传协议定义 |
| [sdk/app/socketModule/socket_module.c](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/sdk/app/socketModule/socket_module.c) | Socket 封装（`creat_tcp_socket`） |

### 工具脚本

| 文件 | 角色 |
|------|------|
| [project/tools/upload_image.py](sdk/TXW81x_FPV-v2.5.4.7-41396/TXW81x_FPV-v2.5.4.7-41396/project/tools/upload_image.py) | PC 端图片上传工具 |

---

## 附录：快速参考

### 常见问题

**Q: 扫描不到目标 WiFi？**
A: 确认目标 AP 是 2.4GHz（不支持 5GHz），信道在 1-12 范围内。

**Q: 连接后无法获取 IP？**
A: 检查路由器 DHCP 是否开启，或者用静态 IP 绕过 DHCP。

**Q: 数据发送失败？**
A: 先 ping 设备 IP 确认网络通。检查 `TCP_SND_BUF` 和 `TCP_WND` 是否足够大。

**Q: 如何调试 WiFi？**
A: 串口日志是主要手段。开启 `WIFI_DEV_ICMP_MONITOR` 可以抓包分析。

### 术语对照

| 术语 | 全称 | 含义 |
|------|------|------|
| AP | Access Point | WiFi 热点 |
| STA | Station | WiFi 客户端 |
| SSID | Service Set Identifier | WiFi 名称 |
| BSSID | Basic Service Set Identifier | AP 的 MAC 地址 |
| RSSI | Received Signal Strength Indicator | 信号强度 (dBm) |
| DHCP | Dynamic Host Configuration Protocol | 自动获取 IP |
| MSS | Maximum Segment Size | TCP 最大分段长度 |
| PS | Power Save | WiFi 省电模式 |
| SAE | Simultaneous Authentication of Equals | WPA3 认证方式 |
