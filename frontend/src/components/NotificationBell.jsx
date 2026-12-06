import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Bell, CheckCheck, Loader2 } from 'lucide-react';
import {
  NOTIFICATIONS_UPDATED_EVENT,
  getUnreadNotificationsCount,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../api/client';
import { formatRelativeTime } from '../utils/formatters';
import { getNotificationMeta } from '../utils/notifications';

const POLL_INTERVAL_MS = 15000;

const NotificationBell = () => {
  const navigate = useNavigate();
  const containerRef = useRef(null);
  const [open, setOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [items, setItems] = useState([]);
  const [listLoadedKey, setListLoadedKey] = useState(0);
  const [listRequestKey, setListRequestKey] = useState(0);
  const [busyAll, setBusyAll] = useState(false);

  // Smart Polling 15s (chỉ khi tab đang hiển thị) + refetch ngay khi focus/đồng bộ event
  useEffect(() => {
    let cancelled = false;

    const fetchUnread = () => {
      if (document.visibilityState === 'hidden') return;
      getUnreadNotificationsCount()
        .then((res) => {
          if (!cancelled) {
            setUnreadCount(Number(res?.unread_count || 0));
          }
        })
        .catch(() => {});
    };

    fetchUnread();
    const timer = window.setInterval(fetchUnread, POLL_INTERVAL_MS);

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        fetchUnread();
      }
    };
    const handleFocus = () => fetchUnread();
    const handleSynced = () => fetchUnread();

    document.addEventListener('visibilitychange', handleVisibility);
    window.addEventListener('focus', handleFocus);
    window.addEventListener(NOTIFICATIONS_UPDATED_EVENT, handleSynced);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', handleVisibility);
      window.removeEventListener('focus', handleFocus);
      window.removeEventListener(NOTIFICATIONS_UPDATED_EVENT, handleSynced);
    };
  }, []);

  // Tải 10 thông báo mới nhất mỗi khi mở dropdown
  useEffect(() => {
    if (!open || listRequestKey === 0) return undefined;
    let cancelled = false;

    listNotifications({ skip: 0, limit: 10 })
      .then((res) => {
        if (cancelled) return;
        setItems(res?.items || []);
        setUnreadCount(Number(res?.unread_count || 0));
        setListLoadedKey(listRequestKey);
      })
      .catch(() => {
        if (!cancelled) {
          setListLoadedKey(listRequestKey);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [open, listRequestKey]);

  // Đóng dropdown khi bấm Esc hoặc click ra ngoài
  useEffect(() => {
    if (!open) return undefined;
    const handleClickOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  const loadingList = open && listLoadedKey !== listRequestKey;

  const handleToggle = () => {
    setOpen((prev) => {
      const next = !prev;
      if (next) {
        setListRequestKey((k) => k + 1);
      }
      return next;
    });
  };

  const handleItemClick = async (item) => {
    setOpen(false);
    if (!item.is_read) {
      setItems((prev) => prev.map((x) => (x.id === item.id ? { ...x, is_read: true } : x)));
      setUnreadCount((prev) => Math.max(0, prev - 1));
      try {
        await markNotificationRead(item.id);
      } catch {
        // Bỏ qua lỗi mạng nhẹ khi đang điều hướng
      }
    }
    const target = item.link && item.link.startsWith('/') ? item.link : '/my-posts?tab=notifications';
    navigate(target);
  };

  const handleMarkAllRead = async () => {
    if (unreadCount <= 0 || busyAll) return;
    setBusyAll(true);
    try {
      await markAllNotificationsRead();
      setItems((prev) => prev.map((x) => ({ ...x, is_read: true })));
      setUnreadCount(0);
    } catch {
      // ignore
    } finally {
      setBusyAll(false);
    }
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={handleToggle}
        aria-label="Thông báo"
        aria-expanded={open}
        title="Thông báo"
        className={`relative p-2 rounded-xl transition-colors cursor-pointer ${
          open
            ? 'bg-[#f0fdfa] text-[#0f766e]'
            : 'text-[#3e4947] hover:text-[#0d1c2e] hover:bg-slate-100'
        }`}
      >
        <Bell size={19} />
        {unreadCount > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-[#dc2626] text-white text-[10px] font-extrabold flex items-center justify-center ring-2 ring-white">
            {unreadCount > 9 ? '9+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Danh sách thông báo"
          className="absolute right-0 mt-2 w-[340px] sm:w-[390px] max-w-[calc(100vw-24px)] bg-white rounded-2xl border border-slate-200 shadow-xl overflow-hidden z-50"
        >
          <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="text-sm font-extrabold text-[#0d1c2e]">Thông báo</span>
              {unreadCount > 0 && (
                <span className="px-2 py-0.5 rounded-full bg-rose-50 text-[#dc2626] text-[11px] font-extrabold">
                  {unreadCount} mới
                </span>
              )}
            </div>
            {unreadCount > 0 && (
              <button
                type="button"
                onClick={handleMarkAllRead}
                disabled={busyAll}
                className="inline-flex items-center gap-1 text-xs font-bold text-[#0f766e] hover:underline disabled:opacity-50 cursor-pointer"
              >
                <CheckCheck size={14} /> Đọc tất cả
              </button>
            )}
          </div>

          <div className="max-h-[380px] overflow-y-auto divide-y divide-slate-100">
            {loadingList ? (
              <div className="py-10 flex items-center justify-center gap-2 text-xs text-[#64748b]">
                <Loader2 size={16} className="animate-spin text-[#0f766e]" />
                Đang tải thông báo...
              </div>
            ) : items.length === 0 ? (
              <div className="py-10 px-4 text-center space-y-1.5">
                <Bell size={24} className="mx-auto text-slate-300" />
                <div className="text-xs font-bold text-[#3e4947]">Chưa có thông báo nào</div>
                <div className="text-[11px] text-[#64748b]">
                  Khi AI tìm thấy bài khớp mới hoặc có xác nhận trao trả, bạn sẽ nhận thông báo tại
                  đây.
                </div>
              </div>
            ) : (
              items.map((item) => {
                const { Icon, bg } = getNotificationMeta(item.type);
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleItemClick(item)}
                    className={`w-full text-left px-4 py-3 flex items-start gap-3 transition-colors cursor-pointer ${
                      item.is_read
                        ? 'bg-white hover:bg-slate-50'
                        : 'bg-[#f0fdfa]/70 hover:bg-[#f0fdfa]'
                    }`}
                  >
                    <div
                      className={`w-9 h-9 rounded-xl shrink-0 flex items-center justify-center ${bg}`}
                    >
                      <Icon size={16} />
                    </div>
                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="flex items-start justify-between gap-2">
                        <span
                          className={`text-xs leading-snug ${
                            item.is_read
                              ? 'font-semibold text-[#334155]'
                              : 'font-extrabold text-[#0d1c2e]'
                          }`}
                        >
                          {item.title}
                        </span>
                        {!item.is_read && (
                          <span className="w-2 h-2 rounded-full bg-[#0f766e] shrink-0 mt-1" />
                        )}
                      </div>
                      <p className="text-[12px] text-[#475569] leading-relaxed line-clamp-2">
                        {item.message}
                      </p>
                      <div className="text-[11px] text-[#64748b]">
                        {formatRelativeTime(item.created_at)}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>

          <div className="px-4 py-2.5 border-t border-slate-100 bg-slate-50/70 text-center">
            <Link
              to="/my-posts?tab=notifications"
              onClick={() => setOpen(false)}
              className="text-xs font-bold text-[#0f766e] hover:underline"
            >
              Xem tất cả thông báo
            </Link>
          </div>
        </div>
      )}
    </div>
  );
};

export default NotificationBell;
