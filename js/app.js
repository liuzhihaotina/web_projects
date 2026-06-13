const STORAGE_KEY = "task-dashboard-data";
const LEGACY_STORAGE_KEYS = [
  "task-dashboard-data-20260613-2",
  "task-dashboard-data-session-20260613-2",
  "task-dashboard-data-cookie-20260613-2",
  "task-dashboard-data-window-name-20260613-2",
];

const defaultTasks = [
  {
    id: 1,
    name: "登录页面开发",
    creator: "张三",
    createdAt: "2026-06-01 09:30",
    status: "进行中",
  },
  {
    id: 2,
    name: "任务列表接口联调",
    creator: "李四",
    createdAt: "2026-06-02 14:15",
    status: "待处理",
  },
  {
    id: 3,
    name: "搜索功能优化",
    creator: "王五",
    createdAt: "2026-06-04 10:20",
    status: "进行中",
  },
  {
    id: 4,
    name: "状态修改交互测试",
    creator: "赵六",
    createdAt: "2026-06-06 16:45",
    status: "进行中",
  },
  {
    id: 5,
    name: "移动端样式适配",
    creator: "张三",
    createdAt: "2026-06-09 11:05",
    status: "待处理",
  },
];

const statusOptions = ["待处理", "进行中", "已完成", "已关闭"];
const statusClassMap = {
  "待处理": "pending",
  "进行中": "processing",
  "已完成": "done",
  "已关闭": "closed",
};

const tableBody = document.querySelector("#taskTableBody");
const searchInput = document.querySelector("#searchInput");
const taskCount = document.querySelector("#taskCount");
const emptyState = document.querySelector("#emptyState");
const resetBtn = document.querySelector("#resetBtn");
let syncTimer = null;

let tasks = loadTasks();

function parseTasks(rawValue) {
  if (!rawValue) {
    return null;
  }

  try {
    const parsed = JSON.parse(rawValue);
    return Array.isArray(parsed) ? parsed : null;
  } catch (error) {
    return null;
  }
}

function loadTasks() {
  try {
    const savedTasks = localStorage.getItem(STORAGE_KEY);
    const parsedSavedTasks = parseTasks(savedTasks);

    if (parsedSavedTasks) {
      return parsedSavedTasks;
    }
  } catch (error) {
    console.warn("localStorage 读取失败，尝试使用旧数据：", error);
  }

  for (const legacyKey of LEGACY_STORAGE_KEYS) {
    try {
      const legacyTasks = localStorage.getItem(legacyKey);
      const parsedLegacyTasks = parseTasks(legacyTasks);

      if (parsedLegacyTasks) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(parsedLegacyTasks));
        return parsedLegacyTasks;
      }
    } catch (error) {
      console.warn(`读取旧存储 ${legacyKey} 失败：`, error);
    }
  }

  return [...defaultTasks];
}

function saveTasks() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(tasks));
}

function syncTasksFromDom() {
  const renderedSelects = tableBody.querySelectorAll("select.status-select");
  let hasChanges = false;

  renderedSelects.forEach((select) => {
    const row = select.closest("tr");
    const taskId = Number(row?.dataset.taskId);
    const task = tasks.find((item) => item.id === taskId);

    if (task && task.status !== select.value) {
      task.status = select.value;
      hasChanges = true;
    }
  });

  if (hasChanges) {
    tasks = [...tasks];
    saveTasks();
    renderTasks();
  }
}

function normalizeKeyword(value) {
  return value.trim().toLowerCase();
}

function getFilteredTasks() {
  const keyword = normalizeKeyword(searchInput.value);

  if (!keyword) {
    return tasks;
  }

  return tasks.filter((task) => {
    const taskName = task.name.toLowerCase();
    const creator = task.creator.toLowerCase();
    return taskName.includes(keyword) || creator.includes(keyword);
  });
}

function createStatusSelect(task) {
  const select = document.createElement("select");
  select.className = "status-select";
  select.setAttribute("aria-label", `修改 ${task.name} 的状态`);

  statusOptions.forEach((status) => {
    const option = document.createElement("option");
    option.value = status;
    option.textContent = status;
    option.selected = task.status === status;
    select.appendChild(option);
  });

  select.addEventListener("change", (event) => {
    updateTaskStatus(task.id, event.target.value);
  });

  return select;
}

function updateTaskStatus(taskId, newStatus) {
  tasks = tasks.map((task) => {
    if (task.id === taskId) {
      return { ...task, status: newStatus };
    }
    return task;
  });

  saveTasks();
  renderTasks();
}

function renderTasks() {
  const filteredTasks = getFilteredTasks();
  tableBody.innerHTML = "";
  taskCount.textContent = filteredTasks.length;
  emptyState.hidden = filteredTasks.length > 0;

  filteredTasks.forEach((task) => {
    const row = document.createElement("tr");
    row.dataset.taskId = String(task.id);

    const nameCell = document.createElement("td");
    nameCell.className = "task-name";
    nameCell.textContent = task.name;

    const creatorCell = document.createElement("td");
    creatorCell.className = "creator";
    creatorCell.textContent = task.creator;

    const createdAtCell = document.createElement("td");
    createdAtCell.className = "created-at";
    createdAtCell.textContent = task.createdAt;

    const statusCell = document.createElement("td");
    const statusWrapper = document.createElement("div");
    statusWrapper.className = "status-badge";

    const dot = document.createElement("span");
    dot.className = `status-dot ${statusClassMap[task.status] || "processing"}`;

    statusWrapper.appendChild(dot);
    statusWrapper.appendChild(createStatusSelect(task));
    statusCell.appendChild(statusWrapper);

    row.append(nameCell, creatorCell, createdAtCell, statusCell);
    tableBody.appendChild(row);
  });
}

searchInput.addEventListener("input", renderTasks);

resetBtn.addEventListener("click", () => {
  tasks = [...defaultTasks];
  saveTasks();
  searchInput.value = "";
  renderTasks();
});

renderTasks();

syncTimer = window.setInterval(syncTasksFromDom, 500);
window.addEventListener("focus", syncTasksFromDom);
window.addEventListener("beforeunload", () => {
  if (syncTimer) {
    window.clearInterval(syncTimer);
  }
});
