import os

def create_project_structure():
    """创建项目目录结构"""
    directories = [
        'src/ui/components',
        'src/ui/components/dialogs',
        'src/ui/widgets',
        'src/core/recognition',
        'src/core/data',
        'src/core/algorithms',
        'src/utils'
    ]
    
    for directory in directories:
        os.makedirs(directory, exist_ok=True)
        # 创建__init__.py文件
        init_file = os.path.join(directory, '__init__.py')
        if not os.path.exists(init_file):
            with open(init_file, 'w', encoding='utf-8') as f:
                f.write('# -*- coding: utf-8 -*-\n')
    
    print("项目结构创建完成!")

if __name__ == "__main__":
    create_project_structure()