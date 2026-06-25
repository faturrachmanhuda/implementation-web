/* ==========================================================================
   SHARED HEADER AND SIDEBAR (SLIDE MENU) JAVASCRIPT
   Handles sidebar toggle, backdrop overlay click, and global notification polling.
   ========================================================================== */

(function () {
  let activeProjectId = '';
  let activeRefinementNotification = null;

  // Utility to read project properties
  function projectValue(obj, keys) {
    if (!obj || typeof obj !== 'object') return '';
    for (const key of keys) {
      if (obj[key] !== undefined && obj[key] !== null) {
        return String(obj[key]);
      }
    }
    return '';
  }

  function getRefinementStorageKey(projectId) {
    return `refinement_seen_${projectId || 'global'}`;
  }

  // Refinement detection logic
  function getProjectRefinementInfo(project) {
    if (!project) return null;

    const marker =
      projectValue(project, ['refined_at', 'refinedAt', 'last_refined_at', 'refinement_at']) ||
      projectValue(project, ['updated_at', 'updatedAt']) ||
      projectValue(project, ['refinement_status', 'refinementStatus', 'refining_status', 'refiningStatus']);
    if (!marker) return null;

    const source = projectValue(project, ['refined_by', 'refinedBy', 'division', 'source_division']);
    const status = projectValue(project, ['refinement_status', 'refinementStatus', 'refining_status', 'refiningStatus']);
    const sourceText = `${source} ${status}`.toLowerCase();
    
    // Check if the source indicates intelligence division or a refinement task
    const isRefinement =
      !sourceText ||
      sourceText.includes('intelligence') ||
      sourceText.includes('intelegence') ||
      sourceText.includes('creation') ||
      sourceText.includes('refin');

    if (!isRefinement) return null;

    return {
      fingerprint: `${projectValue(project, ['id'])}|${marker}|${source}|${status}`,
      message: `${source || 'Divisi Intelligence Creation'} melakukan refining project. Ada data baru yang masuk ke endpoint untuk project ini.`
    };
  }

  function renderRefinementBell(info) {
    const bell = document.getElementById('refinementBell');
    const dot = bell?.querySelector('.notification-dot');
    const message = document.getElementById('refinementNotificationMessage');
    activeRefinementNotification = info;

    if (!bell) return;

    if (!info) {
      bell.classList.add('is-empty');
      bell.classList.remove('has-unread');
      bell.title = 'Belum ada notifikasi refining project';
      bell.setAttribute('aria-label', 'Belum ada notifikasi refining project');
      if (dot) dot.style.display = 'none';
      if (message) message.textContent = 'Belum ada notifikasi refining project.';
      return;
    }

    const seenFingerprint = localStorage.getItem(getRefinementStorageKey(activeProjectId));
    const hasUnread = seenFingerprint !== info.fingerprint;
    bell.classList.toggle('is-empty', !hasUnread);
    bell.classList.toggle('has-unread', hasUnread);
    bell.title = hasUnread ? info.message : 'Notifikasi refining project sudah dibaca';
    bell.setAttribute('aria-label', hasUnread ? info.message : 'Notifikasi refining project sudah dibaca');
    if (dot) dot.style.display = hasUnread ? 'block' : 'none';
    if (message) message.textContent = info.message;
  }

  function closeNotificationPanel() {
    const bell = document.getElementById('refinementBell');
    const panel = document.getElementById('refinementNotificationPanel');
    if (!bell || !panel) return;

    panel.hidden = true;
    bell.setAttribute('aria-expanded', 'false');
  }

  function toggleNotificationPanel() {
    const bell = document.getElementById('refinementBell');
    const panel = document.getElementById('refinementNotificationPanel');
    if (!bell || !panel) return;

    const willOpen = panel.hidden;
    panel.hidden = !willOpen;
    bell.setAttribute('aria-expanded', String(willOpen));
  }

  async function updateRefinementNotification(projectId) {
    try {
      const res = await fetch('/api/projects/', {
        headers: { 'X-Requested-With': 'XMLHttpRequest' }
      });
      if (!res.ok) throw new Error();
      const projects = await res.json();
      const activeProject = Array.isArray(projects)
        ? projects.find((project) => String(project.id || '') === String(projectId || ''))
        : null;
      renderRefinementBell(getProjectRefinementInfo(activeProject));
    } catch {
      renderRefinementBell(null);
    }
  }

  // Load project settings to populate sidebar and check notifications
  async function loadProjectContext() {
    try {
      const res = await fetch('/api/projects/current/', {
        headers: { 'X-Requested-With': 'XMLHttpRequest' }
      });
      if (!res.ok) throw new Error();
      const data = await res.json();
      
      const id = data.project_id || '';
      const name = data.project_name || id || 'Belum ada project aktif';
      activeProjectId = id;

      // Update sidebar elements dynamically
      const sidebarProjectName = document.getElementById('sidebarProjectName');
      const sidebarNavLinks = document.querySelectorAll('.sidebar-menu-link.project-required');

      if (sidebarProjectName) {
        sidebarProjectName.textContent = name;
        if (!id) {
          sidebarProjectName.style.color = '#94a3b8';
          sidebarProjectName.style.fontStyle = 'italic';
        } else {
          sidebarProjectName.style.color = '';
          sidebarProjectName.style.fontStyle = '';
        }
      }

      // Enable/disable navigation links based on project context
      sidebarNavLinks.forEach(link => {
        if (id) {
          link.classList.remove('disabled');
          link.setAttribute('tabindex', '0');
        } else {
          link.classList.add('disabled');
          link.setAttribute('tabindex', '-1');
        }
      });

      if (id) {
        updateRefinementNotification(id);
      } else {
        renderRefinementBell(null);
      }
    } catch (e) {
      renderRefinementBell(null);
    }
  }

  // Initialize event listeners when DOM is loaded
  document.addEventListener('DOMContentLoaded', () => {
    // 1. Sidebar Toggle Mechanics
    const sidebar = document.getElementById('sharedSidebar');
    const overlay = document.getElementById('sidebarOverlay');
    const toggleBtn = document.getElementById('sidebarToggle');
    const closeBtn = document.getElementById('sidebarCloseBtn');

    function openSidebar() {
      if (sidebar && overlay) {
        sidebar.classList.add('active');
        overlay.classList.add('active');
        document.body.style.overflow = 'hidden'; // Prevent scrolling background
      }
    }

    function closeSidebar() {
      if (sidebar && overlay) {
        sidebar.classList.remove('active');
        overlay.classList.remove('active');
        document.body.style.overflow = '';
      }
    }

    if (toggleBtn) toggleBtn.addEventListener('click', openSidebar);
    if (closeBtn) closeBtn.addEventListener('click', closeSidebar);
    if (overlay) overlay.addEventListener('click', closeSidebar);

    // 2. Notification Wrap Mechanics
    const bell = document.getElementById('refinementBell');
    if (bell) {
      bell.addEventListener('click', (e) => {
        e.stopPropagation();
        toggleNotificationPanel();

        if (!activeRefinementNotification) return;
        if (!bell.classList.contains('has-unread')) return;

        localStorage.setItem(
          getRefinementStorageKey(activeProjectId),
          activeRefinementNotification.fingerprint
        );
        renderRefinementBell(activeRefinementNotification);
      });
    }

    // Close notifications panel when clicking outside
    document.addEventListener('click', (event) => {
      const notificationWrap = document.querySelector('.notification-wrap');
      if (notificationWrap && !notificationWrap.contains(event.target)) {
        closeNotificationPanel();
      }
    });

    // 3. Initialize dynamic context
    loadProjectContext();

    // Poll project context and refinement notifications every 5 seconds
    setInterval(() => {
      if (!document.hidden) {
        loadProjectContext();
      }
    }, 5000);
  });
})();
