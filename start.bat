@echo off
echo ========================================
echo    AI桌面助手 - 启动脚本
echo ========================================
echo.

echo 检查Python环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到Python，请先安装Python 3.8或更高版本
    echo 下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)
echo [OK] Python已安装

echo.
echo 检查依赖项...
pip show pynput >nul 2>&1
if errorlevel 1 (
    echo [警告] pynput未安装，正在安装...
    pip install pynput
) else (
    echo [OK] pynput已安装
)

pip show openai >nul 2>&1
if errorlevel 1 (
    echo [警告] 部分依赖项未安装，正在自动安装...
    pip install -r requirements.txt
) else (
    echo [OK] 主要依赖项已安装
)

echo.
echo 启动AI桌面助手...
echo.
echo 提示:
echo   - 快捷键: Ctrl + Alt + Z (显示/隐藏窗口)
echo   - 配置API密钥: 打开"设置"标签页
echo   - 最小化窗口: 点击关闭按钮会最小化到系统托盘
echo   - 退出程序: 右键点击系统托盘图标选择"退出"
echo.
echo ========================================
echo   程序输出 (请检查是否有错误):
echo ========================================
echo.

python -u tray_app.py

echo.
echo ========================================
if errorlevel 1 (
    echo [错误] 程序异常退出，错误码: %errorlevel%
) else (
    echo [信息] 程序已退出
)
echo ========================================
echo.
pause
