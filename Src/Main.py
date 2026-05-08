#!/usr/bin/env python3

import os
import sys
import random
import argparse
from pathlib import Path
import shutil
from enum import Enum


class CorruptionMode(Enum):
    RANDOM_BYTES = "random"      # 随机字节损坏
    ZERO_BYTES = "zero"          # 置零损坏
    FLIP_BITS = "flip"           # 位翻转
    PATTERN = "pattern"          # 模式损坏


class AdvancedFileCorruptor:
    def __init__(self):
        self.temp_suffix = ".tmp"
        
    def validate_arguments(self, input_path, output_path, corruption_percent, mode):
        """验证输入参数"""
        if not os.path.isfile(input_path):
            raise FileNotFoundError(f"输入文件不存在: {input_path}")
            
        if os.path.exists(output_path):
            raise FileExistsError(f"输出文件已存在: {output_path}")
            
        if not (0 <= corruption_percent <= 100):
            raise ValueError("损坏百分比必须在 0-100 之间")
            
        file_size = os.path.getsize(input_path)
        if file_size == 0:
            raise ValueError("输入文件为空")
            
        try:
            CorruptionMode(mode)
        except ValueError:
            raise ValueError(f"不支持的损坏模式: {mode}")
            
        return file_size
    
    def create_temp_file(self, input_path, output_path):
        """创建临时文件"""
        temp_path = output_path + self.temp_suffix
        
        if os.path.exists(temp_path):
            raise FileExistsError(f"临时文件已存在: {temp_path}")
            
        shutil.copy2(input_path, temp_path)
        return temp_path
    
    def corrupt_file(self, input_path, output_path, corruption_percent, 
                    seed=None, mode="random", block_size=1, random_block_size=False,
                    max_block_size=None, progress_callback=None):
        """
        文件损坏函数
        
        参数:
            input_path: 输入文件路径
            output_path: 输出文件路径  
            corruption_percent: 损坏百分比 (0-100)
            seed: 随机种子
            mode: 损坏模式 (random/zero/flip/pattern)
            block_size: 损坏块大小（字节）
            random_block_size: 是否使用随机块大小
            max_block_size: 随机块的最大大小（仅在random_block_size=True时有效）
            progress_callback: 进度回调函数(当前, 总数)
        """
        # 验证参数
        file_size = self.validate_arguments(input_path, output_path, corruption_percent, mode)
        corruption_mode = CorruptionMode(mode)
        
        # 设置随机种子
        if seed is None:
            seed = random.randint(0, 2**32 - 1)
        random.seed(seed)
        
        # 创建临时文件
        temp_path = self.create_temp_file(input_path, output_path)
        
        try:
            # 计算损坏参数
            bytes_to_corrupt = int(file_size * corruption_percent / 100)
            
            if random_block_size:
                # 随机块大小模式
                positions = self._generate_random_block_positions(
                    file_size, bytes_to_corrupt, block_size, max_block_size
                )
            else:
                # 固定块大小模式
                max_positions = file_size - block_size + 1
                num_blocks = min(bytes_to_corrupt // block_size, max_positions)
                positions = random.sample(range(0, max_positions, block_size), num_blocks)
                positions.sort()
            
            with open(temp_path, "r+b") as file:
                # 根据模式选择损坏方法
                if corruption_mode == CorruptionMode.RANDOM_BYTES:
                    self._corrupt_with_callback(file, positions, self._write_random_byte, progress_callback)
                elif corruption_mode == CorruptionMode.ZERO_BYTES:
                    self._corrupt_with_callback(file, positions, self._write_zero_byte, progress_callback)
                elif corruption_mode == CorruptionMode.FLIP_BITS:
                    self._corrupt_with_callback(file, positions, self._write_flipped_bit, progress_callback)
                elif corruption_mode == CorruptionMode.PATTERN:
                    self._corrupt_with_callback(file, positions, self._write_pattern_byte, progress_callback)
            
            # 重命名文件
            os.rename(temp_path, output_path)
            
            return len(positions), seed
            
        except Exception as e:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise e
    
    def _generate_random_block_positions(self, file_size, bytes_to_corrupt, min_block_size, max_block_size):
        """
        生成随机块大小的位置列表
        返回: 每个要损坏的字节位置列表
        """
        if max_block_size is None:
            max_block_size = min(1024, file_size // 10)  # 默认最大块大小
        
        max_block_size = max(min_block_size, min(max_block_size, file_size))
        
        positions = []
        remaining_bytes = bytes_to_corrupt
        used_ranges = []  # 记录已使用的范围，避免重叠
        
        while remaining_bytes > 0 and len(positions) < file_size:
            # 随机选择块大小
            current_block_size = random.randint(min_block_size, max_block_size)
            current_block_size = min(current_block_size, remaining_bytes)
            
            # 寻找可用的起始位置
            max_start = file_size - current_block_size
            if max_start < 0:
                break
            
            # 尝试找到一个不重叠的位置
            attempts = 0
            max_attempts = 100
            found = False
            
            while attempts < max_attempts and not found:
                start_pos = random.randint(0, max_start)
                end_pos = start_pos + current_block_size
                
                # 检查是否与已使用的范围重叠
                overlap = False
                for used_start, used_end in used_ranges:
                    if not (end_pos <= used_start or start_pos >= used_end):
                        overlap = True
                        break
                
                if not overlap:
                    # 添加该范围内的所有位置
                    for pos in range(start_pos, end_pos):
                        if pos < file_size:
                            positions.append(pos)
                    used_ranges.append((start_pos, end_pos))
                    remaining_bytes -= current_block_size
                    found = True
                
                attempts += 1
            
            if not found:
                # 如果找不到不重叠的位置，减少块大小继续尝试
                if max_block_size > min_block_size:
                    max_block_size = max(min_block_size, max_block_size // 2)
                else:
                    break
        
        positions = list(set(positions))  # 去重
        positions.sort()
        return positions
    
    def _write_random_byte(self, file, pos):
        """写入随机字节"""
        file.seek(pos)
        file.write(bytes([random.randint(0, 255)]))
    
    def _write_zero_byte(self, file, pos):
        """写入零字节"""
        file.seek(pos)
        file.write(b'\x00')
    
    def _write_flipped_bit(self, file, pos):
        """写入位翻转后的字节"""
        file.seek(pos)
        original_byte = file.read(1)
        if original_byte:
            original = original_byte[0]
            bit_to_flip = 1 << random.randint(0, 7)
            flipped = original ^ bit_to_flip
            file.seek(pos)
            file.write(bytes([flipped]))
    
    def _write_pattern_byte(self, file, pos, index=0):
        """写入模式字节"""
        pattern = bytes([0xDE, 0xAD, 0xBE, 0xEF])
        file.seek(pos)
        file.write(bytes([pattern[index % len(pattern)]]))
    
    def _corrupt_with_callback(self, file, positions, corrupt_func, progress_callback):
        """带回调的损坏处理"""
        for i, pos in enumerate(positions):
            corrupt_func(file, pos)
            
            if progress_callback and (i % 100 == 0 or i == len(positions) - 1):
                progress_callback(i + 1, len(positions))


class CorruptorGUI:
    """PyQt GUI界面"""
    
    def __init__(self):
        self.corruptor = AdvancedFileCorruptor()
        self.corruptor.mode = "random"
        self.app = None
        self.window = None
        
    def run(self):
        """运行GUI"""
        try:
            from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                                         QHBoxLayout, QLabel, QLineEdit, QPushButton, 
                                         QComboBox, QSpinBox, QDoubleSpinBox, QFileDialog,
                                         QMessageBox, QProgressBar, QGroupBox, QGridLayout,
                                         QTextEdit)
            from PyQt6.QtCore import Qt, QThread, pyqtSignal
            from PyQt6.QtGui import QFont
        except ImportError:
            try:
                from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                                             QHBoxLayout, QLabel, QLineEdit, QPushButton, 
                                             QComboBox, QSpinBox, QDoubleSpinBox, QFileDialog,
                                             QMessageBox, QProgressBar, QGroupBox, QGridLayout,
                                             QTextEdit)
                from PyQt5.QtCore import Qt, QThread, pyqtSignal
                from PyQt5.QtGui import QFont
            except ImportError:
                print("错误: 未找到PyQt6或PyQt5，请先安装: pip install PyQt6")
                sys.exit(1)
        
        self.app = QApplication(sys.argv)
        self.window = self._create_window()
        self.window.show()
        return self.app.exec()
    
    def _create_window(self):
        """创建主窗口"""
        try:
            from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                                         QHBoxLayout, QLabel, QLineEdit, QPushButton, 
                                         QComboBox, QSpinBox, QDoubleSpinBox, QFileDialog,
                                         QMessageBox, QProgressBar, QGroupBox, QGridLayout,
                                         QTextEdit, QCheckBox)
            from PyQt6.QtCore import Qt, QThread, pyqtSignal
            from PyQt6.QtGui import QFont
            PYQT_VERSION = 6
        except ImportError:
            from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                                         QHBoxLayout, QLabel, QLineEdit, QPushButton, 
                                         QComboBox, QSpinBox, QDoubleSpinBox, QFileDialog,
                                         QMessageBox, QProgressBar, QGroupBox, QGridLayout,
                                         QTextEdit, QCheckBox)
            from PyQt5.QtCore import Qt, QThread, pyqtSignal
            from PyQt5.QtGui import QFont
            PYQT_VERSION = 5
        
        class CorruptorWorker(QThread):
            finished = pyqtSignal(bool, str)
            progress = pyqtSignal(int, int)
            
            def __init__(self, corruptor, input_path, output_path, corruption_percent, 
                         seed, mode, block_size, random_block_size, max_block_size):
                super().__init__()
                self.corruptor = corruptor
                self.input_path = input_path
                self.output_path = output_path
                self.corruption_percent = corruption_percent
                self.seed = seed
                self.mode = mode
                self.block_size = block_size
                self.random_block_size = random_block_size
                self.max_block_size = max_block_size
                self._is_running = True
            
            def run(self):
                try:
                    self.corruptor.mode = self.mode
                    
                    def progress_callback(current, total):
                        if self._is_running:
                            self.progress.emit(current, total)
                    
                    count, used_seed = self.corruptor.corrupt_file(
                        self.input_path, self.output_path, self.corruption_percent,
                        self.seed, self.mode, self.block_size, self.random_block_size,
                        self.max_block_size, progress_callback
                    )
                    
                    if self._is_running:
                        self.finished.emit(True, f"成功损坏 {count} 个位置\n使用的随机种子: {used_seed}")
                except Exception as e:
                    if self._is_running:
                        self.finished.emit(False, str(e))
            
            def stop(self):
                self._is_running = False
                self.wait(1000)
        
        class MainWindow(QMainWindow):
            def __init__(self, parent_gui):
                super().__init__()
                self.parent_gui = parent_gui
                self.worker = None
                self.init_ui()
            
            def init_ui(self):
                self.setWindowTitle("文件损坏模拟器")
                self.setMinimumWidth(600)
                
                # 中央部件
                central = QWidget()
                self.setCentralWidget(central)
                layout = QVBoxLayout(central)
                layout.setSpacing(15)
                layout.setContentsMargins(20, 20, 20, 20)
                
                # 标题
                title = QLabel("文件损坏模拟器")
                title_font = QFont()
                title_font.setPointSize(16)
                title_font.setBold(True)
                title.setFont(title_font)
                title.setAlignment(Qt.AlignmentFlag.AlignCenter if PYQT_VERSION == 6 else Qt.AlignCenter)
                layout.addWidget(title)
                
                # 文件选择组
                file_group = QGroupBox("文件选择")
                file_layout = QGridLayout()
                
                # 输入文件
                file_layout.addWidget(QLabel("输入文件:"), 0, 0)
                self.input_edit = QLineEdit()
                file_layout.addWidget(self.input_edit, 0, 1)
                self.input_btn = QPushButton("浏览...")
                self.input_btn.clicked.connect(self.browse_input)
                file_layout.addWidget(self.input_btn, 0, 2)
                
                # 输出文件
                file_layout.addWidget(QLabel("输出文件:"), 1, 0)
                self.output_edit = QLineEdit()
                file_layout.addWidget(self.output_edit, 1, 1)
                self.output_btn = QPushButton("浏览...")
                self.output_btn.clicked.connect(self.browse_output)
                file_layout.addWidget(self.output_btn, 1, 2)
                
                file_group.setLayout(file_layout)
                layout.addWidget(file_group)
                
                # 参数设置组
                param_group = QGroupBox("损坏参数")
                param_layout = QGridLayout()
                
                # 损坏模式
                param_layout.addWidget(QLabel("损坏模式:"), 0, 0)
                self.mode_combo = QComboBox()
                self.mode_combo.addItems(["random", "zero", "flip", "pattern"])
                self.mode_combo.setToolTip("random: 随机字节\nzero: 置零\nflip: 位翻转\npattern: 模式损坏")
                param_layout.addWidget(self.mode_combo, 0, 1)
                
                # 损坏百分比
                param_layout.addWidget(QLabel("损坏百分比:"), 1, 0)
                self.percent_spin = QDoubleSpinBox()
                self.percent_spin.setRange(0, 100)
                self.percent_spin.setValue(10)
                self.percent_spin.setDecimals(2)
                self.percent_spin.setSuffix("%")
                param_layout.addWidget(self.percent_spin, 1, 1)
                
                # 块大小
                param_layout.addWidget(QLabel("块大小:"), 2, 0)
                self.block_spin = QSpinBox()
                self.block_spin.setRange(1, 1024)
                self.block_spin.setValue(1)
                self.block_spin.setSuffix(" 字节")
                param_layout.addWidget(self.block_spin, 2, 1)
                
                # 随机块大小选项
                self.random_block_check = QCheckBox("使用随机块大小")
                self.random_block_check.setChecked(False)
                self.random_block_check.toggled.connect(self.toggle_random_block)
                param_layout.addWidget(self.random_block_check, 3, 0)
                
                # 最大块大小
                self.max_block_label = QLabel("最大块大小:")
                self.max_block_spin = QSpinBox()
                self.max_block_spin.setRange(1, 65536)
                self.max_block_spin.setValue(1024)
                self.max_block_spin.setSuffix(" 字节")
                self.max_block_spin.setEnabled(False)
                param_layout.addWidget(self.max_block_label, 4, 0)
                param_layout.addWidget(self.max_block_spin, 4, 1)
                
                # 随机种子
                param_layout.addWidget(QLabel("随机种子:"), 5, 0)
                seed_layout = QHBoxLayout()
                self.seed_spin = QSpinBox()
                self.seed_spin.setRange(0, 2147483647)
                self.seed_spin.setValue(0)
                self.seed_check = QCheckBox("使用随机种子")
                self.seed_check.setChecked(False)
                self.seed_check.toggled.connect(self.toggle_seed)
                self.toggle_seed(False)
                seed_layout.addWidget(self.seed_spin)
                seed_layout.addWidget(self.seed_check)
                param_layout.addLayout(seed_layout, 5, 1)
                
                param_group.setLayout(param_layout)
                layout.addWidget(param_group)
                
                # 进度条
                self.progress_bar = QProgressBar()
                self.progress_bar.setVisible(False)
                layout.addWidget(self.progress_bar)
                
                # 日志输出
                log_group = QGroupBox("日志")
                log_layout = QVBoxLayout()
                self.log_edit = QTextEdit()
                self.log_edit.setReadOnly(True)
                self.log_edit.setMaximumHeight(150)
                log_layout.addWidget(self.log_edit)
                log_group.setLayout(log_layout)
                layout.addWidget(log_group)
                
                # 按钮
                btn_layout = QHBoxLayout()
                self.start_btn = QPushButton("开始损坏")
                self.start_btn.setStyleSheet("QPushButton { background-color: #ff6b6b; color: white; font-weight: bold; padding: 10px; }")
                self.start_btn.clicked.connect(self.start_corruption)
                btn_layout.addWidget(self.start_btn)
                
                self.clear_btn = QPushButton("清空日志")
                self.clear_btn.clicked.connect(self.clear_log)
                btn_layout.addWidget(self.clear_btn)
                
                layout.addLayout(btn_layout)
                
                # 状态栏
                self.statusBar().showMessage("就绪")
            
            def toggle_seed(self, checked):
                self.seed_spin.setEnabled(checked)
            
            def toggle_random_block(self, checked):
                self.max_block_spin.setEnabled(checked)
                self.max_block_label.setEnabled(checked)
                if checked:
                    self.block_spin.setSuffix(" (最小)")
                else:
                    self.block_spin.setSuffix(" 字节")
            
            def browse_input(self):
                file_path, _ = QFileDialog.getOpenFileName(self, "选择输入文件")
                if file_path:
                    self.input_edit.setText(file_path)
                    # 自动设置输出文件名
                    if not self.output_edit.text():
                        path = Path(file_path)
                        output = path.parent / f"{path.stem}_corrupted{path.suffix}"
                        self.output_edit.setText(str(output))
            
            def browse_output(self):
                file_path, _ = QFileDialog.getSaveFileName(self, "选择输出文件")
                if file_path:
                    self.output_edit.setText(file_path)
            
            def log(self, message):
                self.log_edit.append(message)
            
            def clear_log(self):
                self.log_edit.clear()
            
            def update_progress(self, current, total):
                percent = int(current / total * 100)
                self.progress_bar.setValue(percent)
                self.statusBar().showMessage(f"进度: {current}/{total} ({percent}%)")
            
            def start_corruption(self):
                input_path = self.input_edit.text().strip()
                output_path = self.output_edit.text().strip()
                
                if not input_path or not output_path:
                    QMessageBox.warning(self, "警告", "请选择输入和输出文件")
                    return
                
                if not os.path.isfile(input_path):
                    QMessageBox.critical(self, "错误", f"输入文件不存在: {input_path}")
                    return
                
                if os.path.exists(output_path):
                    reply = QMessageBox.question(self, "确认", 
                                                f"输出文件已存在，是否覆盖?\n{output_path}")
                    if reply != QMessageBox.StandardButton.Yes if PYQT_VERSION == 6 else QMessageBox.Yes:
                        return
                    try:
                        os.remove(output_path)
                    except Exception as e:
                        QMessageBox.critical(self, "错误", f"无法删除现有文件: {e}")
                        return
                
                mode = self.mode_combo.currentText()
                percent = self.percent_spin.value()
                block_size = self.block_spin.value()
                random_block_size = self.random_block_check.isChecked()
                max_block_size = self.max_block_spin.value() if random_block_size else None
                seed = self.seed_spin.value() if self.seed_check.isChecked() else None
                
                self.log(f"开始损坏文件...")
                self.log(f"输入: {input_path}")
                self.log(f"输出: {output_path}")
                self.log(f"模式: {mode}, 百分比: {percent}%")
                if random_block_size:
                    self.log(f"随机块大小: {block_size} - {max_block_size} 字节")
                else:
                    self.log(f"固定块大小: {block_size} 字节")
                
                self.start_btn.setEnabled(False)
                self.progress_bar.setVisible(True)
                self.progress_bar.setValue(0)
                
                self.worker = CorruptorWorker(
                    self.parent_gui.corruptor, input_path, output_path,
                    percent, seed, mode, block_size, random_block_size, max_block_size
                )
                self.worker.progress.connect(self.update_progress)
                self.worker.finished.connect(self.on_finished)
                self.worker.start()
            
            def on_finished(self, success, message):
                self.start_btn.setEnabled(True)
                self.progress_bar.setVisible(False)
                
                if success:
                    self.log(f"完成! {message}")
                    self.statusBar().showMessage("完成")
                    QMessageBox.information(self, "成功", f"文件损坏完成!\n{message}")
                else:
                    self.log(f"错误: {message}")
                    self.statusBar().showMessage("错误")
                    QMessageBox.critical(self, "错误", f"操作失败:\n{message}")
                
                self.worker = None
            
            def closeEvent(self, event):
                if self.worker and self.worker.isRunning():
                    self.worker.stop()
                event.accept()
        
        return MainWindow(self)


def print_help():
    """打印帮助信息"""
    print("""
文件损坏模拟器

用法:
    python Main.py <输入文件> <输出文件> <损坏百分比> [选项]
    python Main.py                                    # 启动GUI模式

参数:
    输入文件路径      - 要损坏的源文件路径
    输出文件路径      - 损坏后的文件保存路径  
    损坏百分比        - 0-100之间的数字

选项:
    --seed SEED              - 随机种子（确保可重复性）
    --mode MODE              - 损坏模式: random, zero, flip, pattern (默认: random)
    --block-size N           - 损坏块大小，字节 (默认: 1)
    --random-block-size      - 使用随机块大小
    --max-block-size N       - 随机块的最大大小 (默认: 1024)

示例:
    python Main.py input.bin output.bin 10
    python Main.py input.jpg output.jpg 5 --seed 12345 --mode zero
    python Main.py data.dat corrupted.dat 20 --mode flip --block-size 4
    python Main.py data.dat corrupted.dat 15 --random-block-size --max-block-size 512
""")


def main():
    # 检查是否有命令行参数
    if len(sys.argv) < 4:
        # 无参数时启动GUI
        gui = CorruptorGUI()
        return gui.run()
    
    # 有参数时使用命令行模式
    corruptor = AdvancedFileCorruptor()
    
    # 解析参数
    input_path = sys.argv[1]
    output_path = sys.argv[2]
    
    # 检查帮助
    if input_path in ("-h", "--help", "/?"):
        print_help()
        return 0
    
    try:
        corruption_percent = float(sys.argv[3])
    except ValueError:
        print(f"错误: 损坏百分比必须是数字", file=sys.stderr)
        return 1
    
    # 解析可选参数
    seed = None
    mode = "random"
    block_size = 1
    random_block_size = False
    max_block_size = None
    
    i = 4
    while i < len(sys.argv):
        if sys.argv[i] == "--seed" and i + 1 < len(sys.argv):
            seed = int(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] == "--mode" and i + 1 < len(sys.argv):
            mode = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--block-size" and i + 1 < len(sys.argv):
            block_size = int(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] == "--random-block-size":
            random_block_size = True
            i += 1
        elif sys.argv[i] == "--max-block-size" and i + 1 < len(sys.argv):
            max_block_size = int(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] in ("-h", "--help"):
            print_help()
            return 0
        else:
            i += 1
    
    try:
        corruptor.mode = mode
        count, used_seed = corruptor.corrupt_file(
            input_path, output_path, corruption_percent, 
            seed, mode, block_size, random_block_size, max_block_size
        )
        print(f"\n文件损坏完成: {output_path}")
        print(f"成功损坏 {count} 个位置")
        print(f"使用的随机种子: {used_seed}")
        if random_block_size:
            print(f"随机块大小范围: {block_size} - {max_block_size or 1024} 字节")
    except KeyboardInterrupt:
        print("\n操作被用户中断")
        sys.exit(1)
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
