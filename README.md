# AI Desktop Assistant - AI桌面助手

一个主动交互式的桌面AI助手，通过自然语言对话管理你的日程、任务、灵感和视频，所有数据保存在本地。

## ✨ 功能特点

### 🤖 智能对话助手
- 支持多种AI API：OpenAI、阿里云百炼、Anthropic等
- OpenAI兼容模式，配置简单
- 基础模式无需API Key也可使用

### 📅 日程管理
- 用自然语言添加日程："明天下午3点有个会议"
- 自动提醒：时间到前弹窗提醒
- 支持重复日程和自定义提醒时间

### 📋 任务管理
- 创建待办任务
- 设置截止时间和优先级
- 标记已完成/取消

### 💡 灵感记录
- 随时记录你的想法和创意
- 支持分类和标签
- 快速搜索和查看

### 🎬 稍后观看
- 保存视频链接
- 自动识别平台（哔哩哔哩、YouTube、抖音等）
- 标记已观看

### 🔔 主动提醒
- 日程时间到前5分钟提醒
- 任务截止前提醒
- 早晨、中午、晚上主动问候
- 最小化到系统托盘，不打扰工作

### 🔒 本地存储
- 所有数据保存在本地JSON文件
- 聊天记录、日程、任务全部本地存储
- 支持手动备份和迁移

## 🚀 快速开始

### 环境要求
- Python 3.8+
- pip（Python包管理器）

### 安装步骤

1. **克隆或下载项目**
```bash
git clone https://github.com/rrandomm424/ai-desktop-assistant.git
cd ai-desktop-assistant
```

2. **安装依赖**
```bash
pip install -r requirements.txt
```

3. **配置API（可选，推荐）**

复制配置模板并填入你的API Key：
```bash
copy config\config.json.example config\config.json
```

编辑 `config/config.json`：
```json
{
  "ai_api": {
    "provider": "bailian",
    "api_key": "你的API-Key",
    "model": "qwen-turbo",
    "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"
  }
}
```

4. **运行程序**

Windows：
```bash
start.bat
```

或直接运行：
```bash
python main.py
```

系统托盘版本：
```bash
python tray_app.py
```

## ⚙️ 配置说明

### 支持的API Provider

| Provider | 值 | 默认模型 | Base URL |
|----------|-----|----------|----------|
| OpenAI | `openai` | `gpt-3.5-turbo` | `https://api.openai.com/v1` |
| 阿里云百炼 | `bailian` / `dashscope` | `qwen-turbo` | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| Anthropic | `anthropic` | `claude-3-sonnet-20240229` | `https://api.anthropic.com/v1` |

### 百炼API配置示例
```json
{
  "provider": "bailian",
  "api_key": "sk-xxxxxxxxxxxx",
  "model": "qwen-turbo",
  "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"
}
```

**可用模型：**
- `qwen-turbo` - 通义千问Turbo（推荐）
- `qwen-plus` - 通义千问Plus
- `qwen-max` - 通义千问Max
- `qwen-long` - 通义千问长文本

## 🎯 使用示例

### 对话式操作
在对话助手标签页，你可以用自然语言：

| 你说 | 助手会 |
|------|--------|
| "明天下午3点开项目会议" | 创建一个日程，自动设置提醒 |
| "我有个想法：做一个AI助手" | 记录灵感到灵感库 |
| "这个视频稍后看：https://bilibili.com/xxx" | 添加到稍后观看列表 |
| "添加一个任务：完成报告" | 创建待办任务 |
| "报告任务完成了" | 标记任务为已完成 |

### 快捷键操作
- `Enter`：发送消息
- 点击关闭按钮：最小化到系统托盘（tray_app.py）

### 基础模式（无API）
即使没有配置API Key，你也可以：

| 关键词 | 功能 |
|--------|------|
| "今天" 或 "日程" | 查看今日概览 |
| "待办" 或 "任务" | 查看待办任务列表 |
| "灵感" | 查看灵感记录 |
| "视频" | 查看稍后观看列表 |

## 📁 项目结构

```
ai-desktop-assistant/
├── config/
│   ├── config.json          # 你的配置（包含API Key，不上传）
│   └── config.json.example  # 配置模板
├── data/                    # 你的数据（不上传）
│   ├── chat_history.json    # 聊天记录
│   ├── schedules.json       # 日程安排
│   ├── tasks.json           # 待办任务
│   ├── inspirations.json    # 灵感记录
│   ├── videos.json          # 稍后观看
│   ├── memories.json        # 记忆存储
│   └── notes.json           # 笔记
├── modules/
│   ├── __init__.py
│   ├── ai_client.py         # AI客户端
│   ├── reminder.py          # 提醒管理
│   └── storage.py           # 存储模块
├── main.py                  # 主程序入口
├── tray_app.py              # 系统托盘版本
├── requirements.txt         # Python依赖
├── start.bat                # Windows启动脚本
├── .gitignore               # Git忽略规则
├── README.md                # 本文件
└── LICENSE                  # MIT许可证
```

## 🔒 隐私安全

### 本地存储
- **所有数据保存在本地**，不上传任何服务器
- API Key只存储在本地 `config.json`
- 聊天记录、日程、任务全部本地JSON存储

### Git安全
- `config.json` 被 `.gitignore` 忽略，不会上传
- `data/` 目录被忽略，保护你的数据
- 只有纯代码部分会被提交

### 数据备份
直接复制 `data/` 目录即可备份所有数据。

## 🔧 开发说明

### 依赖库
- `openai` - OpenAI API客户端（支持兼容模式）
- `pystray` - 系统托盘图标
- `Pillow` - 图像处理
- `schedule` - 定时任务
- `python-dateutil` - 日期处理

### 代码架构
- `modules/storage.py` - 数据模型和JSON存储
- `modules/ai_client.py` - AI API调用和意图解析
- `modules/reminder.py` - 提醒管理和主动交互
- `main.py` - GUI主界面
- `tray_app.py` - 系统托盘集成

## 📝 更新日志

### v1.0.0 (2026-05-03)
- 初始版本发布
- 支持OpenAI、百炼、Anthropic等多种API
- 日程、任务、灵感、稍后观看四大模块
- 系统托盘支持
- 主动提醒功能
- 本地JSON存储

## 🤝 贡献

欢迎提交 Issue 和 Pull Request！

## 📄 许可证

本项目采用 [MIT License](LICENSE) 许可证。

## 🙏 致谢

- [OpenAI](https://openai.com) - API服务
- [阿里云百炼](https://bailian.console.aliyun.com) - API服务
- [pystray](https://github.com/moses-palmer/pystray) - 系统托盘库

---

**Enjoy your AI Assistant! 🎉**
