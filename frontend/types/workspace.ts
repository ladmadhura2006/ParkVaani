export type TaskPriority = "low" | "medium" | "high";

export type TaskStatus = "todo" | "in_progress" | "done";

export interface Task {
  id: string;
  title: string;
  priority: TaskPriority;
  status: TaskStatus;
  due_date?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface Note {
  id: string;
  title: string;
  content?: string;
  tags?: string[];
  created_at?: string;
  updated_at: string;
}

export interface CalendarEvent {
  id: string;
  title: string;
  description?: string;
  starts_at: string;
  ends_at?: string;
  location?: string;
}

export interface User {
  id: string;
  full_name: string;
  email: string;
  created_at?: string;
}

export interface WorkspacePreferences {
  theme: "light" | "dark" | "system";
  compact_mode: boolean;
  default_task_priority: TaskPriority;
  daily_digest_enabled: boolean;
}

export interface WorkspaceDocument {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: "uploaded" | "indexed";
  owner_id: string;
  created_at: string;
}
