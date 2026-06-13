# web_projects
搭建网站学习，主分支不放项目，项目间均以分支隔离

# 任务管理看板

一个纯 HTML + CSS + JavaScript 的任务管理网站。

## 功能

- 表格展示任务名、创建人、创建时间、状态
- 用户可以手动修改任务状态
- 支持按任务名或创建人搜索
- 支持模糊搜索
- 状态修改会保存到浏览器 localStorage
- 支持恢复示例数据

## 项目目录

```text
task-dashboard/
├── index.html
├── css/
│   └── style.css
├── js/
│   └── app.js
└── README.md
```

## 使用方式

### 方式一

直接双击 `index.html`，或使用本地静态服务器运行。

例如使用 VS Code 的 Live Server 插件打开项目即可。

### 方式二

# 进入项目目录
cd task-dashboard

# 启动HTTP服务
python -m http.server 3000
