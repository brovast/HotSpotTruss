#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ANSYS差值计算模块
实现ANSYS两个RST文件的差值计算功能
"""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any


def generate_apdl_input(config: Dict[str, str]) -> str:
    """
    生成APDL输入文件内容
    
    Args:
        config: 配置字典，包含以下键值：
            - apdl_path: APDL路径
            - work_dir: 工作目录（也是ansys_work_dir）
            - db_file: DB文件名
            - rst_file1: 第一个RST文件名
            - rst_file2: 第二个RST文件名
            - output_rst: 输出RST文件名
    
    Returns:
        str: APDL命令字符串
    """
    apdl_content = f"""
/BATCH  
/input,start,ans,'{config['apdl_path']}'
/CWD,'{config['work_dir']}'
/FILNAME,{config['db_file']},0
/GRA,POWER
/GST,ON
/PLO,INFO,3
/GRO,CURL,ON
/CPLANE,1   
/REPLOT,RESIZE  
WPSTYLE,,,,,,,,0
RESUME  
/post1  
file,{config['rst_file1']},rst
set,last
*get,LSNUM,active,0,set,lstp
lcdef,1,LSNUM   
file,{config['rst_file2']},rst
set,last
lcoper,sub,1
RESWRITE,'{config['output_rst']}'
FINISH  
! /EXIT,NOSAV
""".strip()
    
    return apdl_content


def create_batch_file(config: Dict[str, str]) -> str:
    """
    创建批处理文件内容
    
    Args:
        config: 配置字典
    
    Returns:
        str: 批处理文件内容
    """
    batch_content = f"""@echo off
setlocal

:: 设置ANSYS可执行文件路径
set ANSYS_PATH="{config['ansys_path']}"

:: 设置cmd工作目录
set WORK_DIR="{config['work_dir']}"

:: 设置inp输入文件名称
set INPUT_FILE="apdl_commands.inp"

:: 创建APDL输入文件
(
echo /BATCH  
echo /input,start,ans,'{config['apdl_path']}'
echo /CWD,'{config['work_dir']}'
echo /FILNAME,{config['db_file']},0
echo /GRA,POWER
echo /GST,ON
echo /PLO,INFO,3
echo /GRO,CURL,ON
echo /CPLANE,1   
echo /REPLOT,RESIZE  
echo WPSTYLE,,,,,,,,0
echo RESUME  
echo /post1  
echo file,{config['rst_file1']},rst
echo set,last
echo *get,LSNUM,active,0,set,lstp
echo lcdef,1,LSNUM   
echo file,{config['rst_file2']},rst
echo set,last
echo lcoper,sub,1
echo RESWRITE,'{config['output_rst']}'
echo FINISH  
echo ! /EXIT,NOSAV   
) > %INPUT_FILE%

:: 切换到工作目录
cd /d %WORK_DIR%

:: 运行ANSYS执行APDL命令
%ANSYS_PATH% -b -i %INPUT_FILE% -o output.txt

:: 可选：执行完成后删除临时文件
:: del %INPUT_FILE%

endlocal
"""
    
    return batch_content


def execute_ansys_diff_calculation(config: Dict[str, str]) -> Dict[str, Any]:
    """
    执行ANSYS差值计算
    
    Args:
        config: 配置字典
    
    Returns:
        Dict[str, Any]: 执行结果，包含success字段和相关信息
    """
    try:
        # 验证输入参数
        required_keys = ['ansys_path', 'apdl_path', 'work_dir', 'db_file', 
                        'rst_file1', 'rst_file2', 'output_rst']
        for key in required_keys:
            if not config.get(key):
                return {
                    'success': False,
                    'error': f'缺少必要参数: {key}'
                }
        
        # 检查ANSYS可执行文件是否存在
        if not os.path.exists(config['ansys_path']):
            return {
                'success': False,
                'error': f'ANSYS可执行文件不存在: {config["ansys_path"]}'
            }
        
        # 检查工作目录是否存在，如果不存在则创建
        work_dir = Path(config['work_dir'])
        if not work_dir.exists():
            work_dir.mkdir(parents=True, exist_ok=True)
        
        # 切换到工作目录
        original_dir = os.getcwd()
        os.chdir(work_dir)
        
        try:
            # 生成APDL输入文件
            apdl_content = generate_apdl_input(config)
            input_file = work_dir / "apdl_commands.inp"
            
            with open(input_file, 'w', encoding='utf-8') as f:
                f.write(apdl_content)
            
            # 构建ANSYS命令
            ansys_cmd = [
                config['ansys_path'],
                '-b',  # 批处理模式
                '-i', str(input_file),  # 输入文件
                '-o', 'output.txt'  # 输出文件
            ]
            
            # 执行ANSYS命令
            process = subprocess.run(
                ansys_cmd,
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=3600  # 1小时超时
            )
            
            # 检查执行结果
            if process.returncode == 0:
                output_file = work_dir / f"{config['output_rst']}.rst"
                return {
                    'success': True,
                    'output_file': str(output_file),
                    'stdout': process.stdout,
                    'stderr': process.stderr
                }
            else:
                return {
                    'success': False,
                    'error': f'ANSYS执行失败，返回代码: {process.returncode}',
                    'stdout': process.stdout,
                    'stderr': process.stderr
                }
        
        finally:
            # 恢复原始工作目录
            os.chdir(original_dir)
    
    except subprocess.TimeoutExpired:
        return {
            'success': False,
            'error': 'ANSYS执行超时'
        }
    except Exception as e:
        return {
            'success': False,
            'error': f'执行过程中发生错误: {str(e)}'
        }


def create_and_run_batch_file(config: Dict[str, str]) -> Dict[str, Any]:
    """
    创建并运行批处理文件（备用方法）
    
    Args:
        config: 配置字典
    
    Returns:
        Dict[str, Any]: 执行结果
    """
    try:
        # 生成批处理文件内容
        batch_content = create_batch_file(config)
        
        # 创建临时批处理文件
        with tempfile.NamedTemporaryFile(mode='w', suffix='.bat', delete=False) as f:
            f.write(batch_content)
            batch_file = f.name
        
        try:
            # 执行批处理文件
            process = subprocess.run(
                [batch_file],
                shell=True,
                capture_output=True,
                text=True,
                timeout=3600
            )
            
            if process.returncode == 0:
                output_file = Path(config['work_dir']) / f"{config['output_rst']}.rst"
                return {
                    'success': True,
                    'output_file': str(output_file),
                    'stdout': process.stdout,
                    'stderr': process.stderr
                }
            else:
                return {
                    'success': False,
                    'error': f'批处理执行失败，返回代码: {process.returncode}',
                    'stdout': process.stdout,
                    'stderr': process.stderr
                }
        
        finally:
            # 删除临时批处理文件
            try:
                os.unlink(batch_file)
            except:
                pass
    
    except subprocess.TimeoutExpired:
        return {
            'success': False,
            'error': '批处理执行超时'
        }
    except Exception as e:
        return {
            'success': False,
            'error': f'创建或执行批处理文件时发生错误: {str(e)}'
        }


def validate_config(config: Dict[str, str]) -> Dict[str, Any]:
    """
    验证配置参数
    
    Args:
        config: 配置字典
    
    Returns:
        Dict[str, Any]: 验证结果
    """
    errors = []
    warnings = []
    
    # 检查必要参数
    required_keys = ['ansys_path', 'apdl_path', 'work_dir', 'db_file', 
                    'rst_file1', 'rst_file2', 'output_rst']
    
    for key in required_keys:
        if not config.get(key, '').strip():
            errors.append(f'缺少必要参数: {key}')
    
    if errors:
        return {'valid': False, 'errors': errors, 'warnings': warnings}
    
    # 检查文件和路径是否存在
    if not os.path.exists(config['ansys_path']):
        errors.append(f'ANSYS可执行文件不存在: {config["ansys_path"]}')
    
    if not os.path.exists(config['apdl_path']):
        warnings.append(f'APDL路径不存在: {config["apdl_path"]}')
    
    work_dir = Path(config['work_dir'])
    if not work_dir.exists():
        warnings.append(f'工作目录不存在，将会自动创建: {config["work_dir"]}')
    
    # 检查RST文件
    rst1_path = work_dir / f"{config['rst_file1']}.rst"
    rst2_path = work_dir / f"{config['rst_file2']}.rst"
    
    if not rst1_path.exists():
        warnings.append(f'第一个RST文件不存在: {rst1_path}')
    
    if not rst2_path.exists():
        warnings.append(f'第二个RST文件不存在: {rst2_path}')
    
    # 检查DB文件
    db_path = work_dir / f"{config['db_file']}.db"
    if not db_path.exists():
        warnings.append(f'DB文件不存在: {db_path}')
    
    return {
        'valid': len(errors) == 0,
        'errors': errors,
        'warnings': warnings
    }

