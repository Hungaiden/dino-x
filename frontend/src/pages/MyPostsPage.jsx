import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  Bell,
  CheckCheck,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Edit3,
  FolderHeart,
  Handshake,
  Loader2,
  Lock,
  Mail,
  Phone,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  User as UserIcon,
  X,
  XCircle,
} from 'lucide-react';
import {
  NOTIFICATIONS_UPDATED_EVENT,
  changePassword,
  confirmMatch,
  deletePost,
  extractApiErrorMessage,
  getMyMatches,
  getUnreadNotificationsCount,
  listMyPosts,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  rejectMatch,
  resolveMatch,
  updatePost,
  updatePostStatus,
} from '../api/client';
import Modal from '../components/Modal';
import SafeImage from '../components/SafeImage';
import { useAuth } from '../context/useAuth';
import { copyTextToClipboard } from '../utils/clipboard';
import {
  POST_STATUS_LABELS,
  formatPercent,
  formatRelativeTime,
  formatShortCode,
} from '../utils/formatters';
import { getNotificationMeta } from '../utils/notifications';

const VALID_SECTIONS = new Set(['posts', 'matches', 'notifications', 'profile']);
const POSTS_PAGE_SIZE = 20;
const NOTIFS_PAGE_SIZE = 20;

const MyPostsPage = () => {
  const { user, isAuthenticated, loading: authLoading, updateProfile, logout } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const tabParam = searchParams.get('tab');
  const targetMatchId = searchParams.get('match') || '';
  const activeSection = VALID_SECTIONS.has(tabParam) ? tabParam : 'posts';
  const setActiveSection = useCallback(
    (nextTab) => {
      const safeTab = VALID_SECTIONS.has(nextTab) ? nextTab : 'posts';
      setSearchParams({ tab: safeTab }, { replace: true });
    },
    [setSearchParams]
  );

  const [myPosts, setMyPosts] = useState([]);
  const [postsTotal, setPostsTotal] = useState(0);
  const [postsPage, setPostsPage] = useState(0);
  const [myMatches, setMyMatches] = useState([]);
  const [claimRoleChoice, setClaimRoleChoice] = useState({ matchId: '', tab: 'found' });
  const [matchFilterChoice, setMatchFilterChoice] = useState({ matchId: '', filter: 'all' });
  const matchStatusFilter =
    matchFilterChoice.matchId === targetMatchId ? matchFilterChoice.filter : 'all';
  const setMatchStatusFilter = (nextFilter) =>
    setMatchFilterChoice({ matchId: targetMatchId, filter: nextFilter });
  const [loadedKey, setLoadedKey] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');
  const [copiedKey, setCopiedKey] = useState(null);

  // Notifications state
  const [notifications, setNotifications] = useState([]);
  const [notifTotal, setNotifTotal] = useState(0);
  const [notifUnreadCount, setNotifUnreadCount] = useState(0);
  const [notifFilter, setNotifFilter] = useState('all'); // 'all' | 'unread'
  const [notifPage, setNotifPage] = useState(0);
  const [notifLoadedKey, setNotifLoadedKey] = useState('');
  const [notifReloadTick, setNotifReloadTick] = useState(0);
  const [notifBusyAll, setNotifBusyAll] = useState(false);

  // Edit post modal
  const [editingPost, setEditingPost] = useState(null);
  const [editTitle, setEditTitle] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [editLocation, setEditLocation] = useState('');
  const [editModalError, setEditModalError] = useState('');

  // Profile & password forms (derive defaults from user without sync setState in effect)
  const [profileDraft, setProfileDraft] = useState({ userId: null, name: null, phone: null });
  const profileName =
    profileDraft.userId === user?.id && profileDraft.name !== null
      ? profileDraft.name
      : user?.full_name || '';
  const profilePhone =
    profileDraft.userId === user?.id && profileDraft.phone !== null
      ? profileDraft.phone
      : user?.phone || '';
  const [currPw, setCurrPw] = useState('');
  const [newPw, setNewPw] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionBusyId, setActionBusyId] = useState(null);

  // Confirm match modal with verification_note
  const [confirmingMatch, setConfirmingMatch] = useState(null);
  const [verifyNote, setVerifyNote] = useState('');
  const [confirmModalError, setConfirmModalError] = useState('');

  const requestKey = isAuthenticated
    ? `${user?.id || ''}|${postsPage}|${targetMatchId}|${reloadTick}`
    : '';

  useEffect(() => {
    if (!isAuthenticated) return undefined;
    let cancelled = false;

    Promise.all([
      listMyPosts({ skip: postsPage * POSTS_PAGE_SIZE, limit: POSTS_PAGE_SIZE }),
      getMyMatches({ limit: 100 }),
    ])
      .then(([postsRes, matchesRes]) => {
        if (cancelled) return;
        const postItems = postsRes.items || [];
        const totalPosts = Number(postsRes.total ?? postItems.length);
        if (postsPage > 0 && postItems.length === 0 && totalPosts > 0) {
          setPostsPage(Math.max(0, Math.ceil(totalPosts / POSTS_PAGE_SIZE) - 1));
          return;
        }
        setMyPosts(postItems);
        setPostsTotal(totalPosts);
        setMyMatches(matchesRes.items || []);
        setLoadError('');
        setLoadedKey(requestKey);
      })
      .catch((err) => {
        if (cancelled) return;
        setLoadError(
          extractApiErrorMessage(err, 'Không thể tải dữ liệu tài khoản. Vui lòng thử lại.')
        );
        setLoadedKey(requestKey);
      });

    return () => {
      cancelled = true;
    };
  }, [isAuthenticated, postsPage, requestKey]);

  const loading = Boolean(isAuthenticated) && loadedKey !== requestKey;
  const loadWorkspace = () => setReloadTick((t) => t + 1);

  const notifRequestKey =
    isAuthenticated && activeSection === 'notifications'
      ? `${user?.id || ''}|${notifFilter}|${notifPage}|${notifReloadTick}`
      : '';

  // Tải số thông báo chưa đọc cho badge sidebar & đồng bộ với Navbar bell
  useEffect(() => {
    if (!isAuthenticated) return undefined;
    let cancelled = false;
    const syncUnread = () => {
      getUnreadNotificationsCount()
        .then((res) => {
          if (!cancelled) {
            setNotifUnreadCount(Number(res?.unread_count || 0));
          }
        })
        .catch(() => {});
    };
    syncUnread();
    const handleSynced = () => {
      syncUnread();
      setNotifReloadTick((t) => t + 1);
    };
    window.addEventListener(NOTIFICATIONS_UPDATED_EVENT, handleSynced);
    return () => {
      cancelled = true;
      window.removeEventListener(NOTIFICATIONS_UPDATED_EVENT, handleSynced);
    };
  }, [isAuthenticated, user?.id]);

  // Tải danh sách thông báo khi đang mở tab Thông báo
  useEffect(() => {
    if (!notifRequestKey) return undefined;
    let cancelled = false;

    listNotifications({
      unread_only: notifFilter === 'unread',
      skip: notifPage * NOTIFS_PAGE_SIZE,
      limit: NOTIFS_PAGE_SIZE,
    })
      .then((res) => {
        if (cancelled) return;
        const notifItems = res?.items || [];
        const totalNotifs = Number(res?.total ?? notifItems.length);
        if (notifPage > 0 && notifItems.length === 0 && totalNotifs > 0) {
          setNotifPage(Math.max(0, Math.ceil(totalNotifs / NOTIFS_PAGE_SIZE) - 1));
          return;
        }
        setNotifications(notifItems);
        setNotifTotal(totalNotifs);
        setNotifUnreadCount(Number(res?.unread_count || 0));
        setNotifLoadedKey(notifRequestKey);
      })
      .catch(() => {
        if (!cancelled) {
          setNotifLoadedKey(notifRequestKey);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [notifRequestKey, notifFilter, notifPage]);

  const notifLoading =
    Boolean(isAuthenticated) &&
    activeSection === 'notifications' &&
    notifLoadedKey !== notifRequestKey;

  // Cuộn mượt tới đúng thẻ yêu cầu khi điều hướng từ thông báo (?tab=matches&match=...)
  useEffect(() => {
    if (activeSection !== 'matches' || !targetMatchId || loading) return undefined;
    const timer = window.setTimeout(() => {
      const el = document.getElementById(`match-card-${targetMatchId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }, 80);
    return () => window.clearTimeout(timer);
  }, [activeSection, targetMatchId, loading, myMatches]);

  const handleNotificationClick = async (item) => {
    if (!item.is_read) {
      setNotifications((prev) => prev.map((x) => (x.id === item.id ? { ...x, is_read: true } : x)));
      setNotifUnreadCount((prev) => Math.max(0, prev - 1));
      try {
        await markNotificationRead(item.id);
      } catch {
        // ignore
      }
    }
    if (item.link && item.link.startsWith('/')) {
      navigate(item.link);
    }
  };

  const handleMarkAllNotifsRead = async () => {
    if (notifUnreadCount <= 0 || notifBusyAll) return;
    setNotifBusyAll(true);
    try {
      await markAllNotificationsRead();
      setNotifications((prev) => prev.map((x) => ({ ...x, is_read: true })));
      setNotifUnreadCount(0);
      if (notifFilter === 'unread') {
        setNotifications([]);
        setNotifTotal(0);
      }
      setNotice('Đã đánh dấu tất cả thông báo là đã đọc.');
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể cập nhật trạng thái thông báo.'));
    } finally {
      setNotifBusyAll(false);
    }
  };

  const handleCopyPhone = async (matchId, phone) => {
    const ok = await copyTextToClipboard(phone);
    if (ok) {
      setCopiedKey(matchId);
      window.setTimeout(() => {
        setCopiedKey((prev) => (prev === matchId ? null : prev));
      }, 2000);
    }
  };

  if (authLoading) {
    return (
      <div className="py-24 flex flex-col items-center justify-center gap-3 text-[#64748b]">
        <Loader2 size={28} className="animate-spin text-[#0f766e]" />
        <span className="text-sm font-medium">Đang kiểm tra phiên đăng nhập...</span>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="max-w-lg mx-auto px-4 py-16 text-center">
        <div className="bg-white rounded-3xl border border-slate-200 p-8 shadow-sm space-y-4">
          <ShieldCheck size={32} className="text-[#0f766e] mx-auto" />
          <h2 className="text-xl font-extrabold text-[#0d1c2e]">
            Đăng nhập để quản lý Tin của tôi &amp; Yêu cầu xác minh
          </h2>
          <p className="text-sm text-[#64748b]">
            Theo dõi các tin bạn đã đăng, duyệt đặc điểm bí mật 2 chiều và mở khóa liên hệ an toàn.
          </p>
          <button
            type="button"
            onClick={() =>
              navigate('/login', {
                state: { from: `/my-posts${activeSection !== 'posts' ? `?tab=${activeSection}` : ''}` },
              })
            }
            className="px-6 py-2.5 rounded-xl bg-[#0f766e] text-white text-sm font-bold cursor-pointer"
          >
            Đăng nhập ngay
          </button>
        </div>
      </div>
    );
  }

  const handleSaveEditPost = async (e) => {
    e.preventDefault();
    if (!editingPost) return;
    setBusy(true);
    setEditModalError('');
    try {
      await updatePost(editingPost.id, {
        title: editTitle.trim(),
        description: editDesc.trim(),
        location_name: editLocation.trim(),
      });
      setEditingPost(null);
      setEditModalError('');
      setNotice('Đã cập nhật nội dung bài đăng.');
      await loadWorkspace();
    } catch (err) {
      setEditModalError(extractApiErrorMessage(err, 'Lỗi khi cập nhật bài đăng.'));
    } finally {
      setBusy(false);
    }
  };

  const handleChangePostStatus = async (postId, status) => {
    setActionBusyId(postId);
    try {
      await updatePostStatus(postId, status);
      setNotice(`Đã đổi trạng thái bài đăng sang: ${POST_STATUS_LABELS[status]}`);
      await loadWorkspace();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể cập nhật trạng thái.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleDeletePost = async (postId) => {
    if (!window.confirm('Bạn chắc chắn muốn xóa bài đăng này và toàn bộ ảnh liên quan?')) return;
    setActionBusyId(postId);
    try {
      await deletePost(postId);
      setNotice('Đã xóa bài đăng thành công.');
      await loadWorkspace();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể xóa bài đăng.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleDirectApproveClaim = async (matchId) => {
    setActionBusyId(matchId);
    try {
      const res = await confirmMatch(matchId, null);
      setNotice(
        res.contact_unlocked
          ? 'Đã xác nhận đúng chủ! SĐT & Email liên hệ đã được mở khóa cho hai bên.'
          : 'Đã xác nhận từ phía bạn.'
      );
      await loadWorkspace();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể xác nhận yêu cầu nhận đồ.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleConfirmMatchSubmit = async (e) => {
    e.preventDefault();
    if (!confirmingMatch) return;
    setActionBusyId(confirmingMatch.match_id);
    setConfirmModalError('');
    try {
      const res = await confirmMatch(confirmingMatch.match_id, verifyNote.trim() || null);
      setConfirmingMatch(null);
      setVerifyNote('');
      setConfirmModalError('');
      setNotice(
        res.contact_unlocked
          ? 'Cả hai bên đã đồng thuận! SĐT & Email liên hệ đã được mở khóa.'
          : 'Đã xác nhận từ phía bạn. Chờ bên còn lại xác nhận để mở khóa liên hệ.'
      );
      await loadWorkspace();
    } catch (err) {
      setConfirmModalError(extractApiErrorMessage(err, 'Không thể xác nhận.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleRejectMatch = async (matchId) => {
    setActionBusyId(matchId);
    try {
      await rejectMatch(matchId);
      setNotice('Đã từ chối gợi ý khớp này.');
      await loadWorkspace();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể từ chối.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleResolveMatch = async (matchId) => {
    setActionBusyId(matchId);
    try {
      await resolveMatch(matchId);
      setNotice('Đã xác nhận bàn giao đồ xong! Cả 2 bài đăng đã chuyển sang Đã trao trả.');
      await loadWorkspace();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể hoàn tất bàn giao.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await updateProfile({ full_name: profileName.trim(), phone: profilePhone.trim() });
      setProfileDraft({ userId: null, name: null, phone: null });
      setNotice('Đã cập nhật hồ sơ cá nhân.');
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể cập nhật hồ sơ.'));
    } finally {
      setBusy(false);
    }
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await changePassword({ current_password: currPw, new_password: newPw });
      setCurrPw('');
      setNewPw('');
      logout();
      navigate('/login', {
        replace: true,
        state: {
          from: '/my-posts?tab=profile',
          notice:
            'Đổi mật khẩu thành công. Các phiên đăng nhập cũ đã hết hiệu lực — vui lòng đăng nhập lại bằng mật khẩu mới.',
        },
      });
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Mật khẩu hiện tại không đúng.'));
    } finally {
      setBusy(false);
    }
  };

  const isMatchResolved = (m) =>
    Boolean(
      m.is_resolved ||
        (m.status === 'confirmed' &&
          (m.my_post_status === 'resolved' || m.counterpart_post?.status === 'resolved'))
    );
  const handoverResolvedPostIds = new Set(
    myMatches.filter((m) => isMatchResolved(m)).map((m) => String(m.my_post_id))
  );

  const incomingClaims = myMatches.filter((m) => m.my_post_type === 'found');
  const sentClaims = myMatches.filter((m) => m.my_post_type === 'lost');
  const targetInSent = Boolean(targetMatchId && sentClaims.some((m) => m.match_id === targetMatchId));
  const targetInIncoming = Boolean(
    targetMatchId && incomingClaims.some((m) => m.match_id === targetMatchId)
  );
  const claimRoleTab =
    claimRoleChoice.matchId === targetMatchId
      ? claimRoleChoice.tab
      : targetInSent
        ? 'lost'
        : targetInIncoming
          ? 'found'
          : claimRoleChoice.tab;
  const setClaimRoleTab = (nextTab) => setClaimRoleChoice({ matchId: targetMatchId, tab: nextTab });
  const roleMatches = claimRoleTab === 'found' ? incomingClaims : sentClaims;
  const filteredMatches = roleMatches.filter((m) => {
    if (matchStatusFilter === 'all') return true;
    if (matchStatusFilter === 'resolved') return isMatchResolved(m);
    if (matchStatusFilter === 'confirmed') return m.status === 'confirmed' && !isMatchResolved(m);
    return m.status === matchStatusFilter;
  });
  const pendingIncomingCount = incomingClaims.filter(
    (m) => m.status === 'pending' && !m.my_confirmed
  ).length;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Sidebar matching Figma 1:1656 */}
        <aside className="lg:col-span-3 space-y-4">
          <div className="bg-white rounded-3xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center gap-3">
              <div className="w-12 h-12 rounded-2xl bg-[#0f766e] text-white font-extrabold text-lg flex items-center justify-center">
                {(user?.full_name || user?.email || 'U').slice(0, 1).toUpperCase()}
              </div>
              <div className="min-w-0">
                <div className="text-sm font-extrabold text-[#0d1c2e] truncate">
                  {user?.full_name || 'Thành viên'}
                </div>
                <div className="text-xs text-[#64748b] truncate">{user?.email}</div>
              </div>
            </div>

            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#f0fdfa] border border-[#ccfbf1] text-[11px] font-bold text-[#0f766e]">
              <Lock size={12} /> SĐT đang ẩn mặc định
            </div>

            <nav className="space-y-1 pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setActiveSection('posts')}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-bold cursor-pointer ${
                  activeSection === 'posts'
                    ? 'bg-[#f0fdfa] text-[#0f766e]'
                    : 'text-[#475569] hover:bg-slate-50'
                }`}
              >
                <span className="inline-flex items-center gap-2">
                  <FolderHeart size={16} /> Tin đã đăng của tôi
                </span>
                <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[11px]">
                  {postsTotal}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveSection('matches')}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-bold cursor-pointer ${
                  activeSection === 'matches'
                    ? 'bg-[#f0fdfa] text-[#0f766e]'
                    : 'text-[#475569] hover:bg-slate-50'
                }`}
              >
                <span className="inline-flex items-center gap-2">
                  <Handshake size={16} /> Yêu cầu nhận / trả
                </span>
                <span
                  title="Số yêu cầu đến đang chờ bạn duyệt"
                  className={`px-2 py-0.5 rounded-full text-[11px] ${
                    pendingIncomingCount > 0
                      ? 'bg-amber-500 text-white font-extrabold'
                      : 'bg-white border border-slate-200 text-[#64748b]'
                  }`}
                >
                  {pendingIncomingCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveSection('notifications')}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-bold cursor-pointer ${
                  activeSection === 'notifications'
                    ? 'bg-[#f0fdfa] text-[#0f766e]'
                    : 'text-[#475569] hover:bg-slate-50'
                }`}
              >
                <span className="inline-flex items-center gap-2">
                  <Bell size={16} /> Thông báo
                </span>
                <span
                  title="Số thông báo chưa đọc"
                  className={`px-2 py-0.5 rounded-full text-[11px] ${
                    notifUnreadCount > 0
                      ? 'bg-[#dc2626] text-white font-extrabold'
                      : 'bg-white border border-slate-200 text-[#64748b]'
                  }`}
                >
                  {notifUnreadCount > 99 ? '99+' : notifUnreadCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveSection('profile')}
                className={`w-full flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-sm font-bold cursor-pointer ${
                  activeSection === 'profile'
                    ? 'bg-[#f0fdfa] text-[#0f766e]'
                    : 'text-[#475569] hover:bg-slate-50'
                }`}
              >
                <UserIcon size={16} /> Hồ sơ cá nhân
              </button>
            </nav>
          </div>

          {/* Anti-scam safety notice from Figma */}
          <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4 text-xs text-amber-950 space-y-1.5">
            <div className="font-extrabold flex items-center gap-1.5 text-amber-800">
              <AlertTriangle size={15} /> Lưu ý an toàn
            </div>
            <p className="leading-relaxed">
              Tuyệt đối không gửi phí giữ đồ hoặc chuyển khoản trước khi nhận lại hiện vật trực
              tiếp tại nơi công cộng.
            </p>
          </div>
        </aside>

        {/* Right Workspace */}
        <section className="lg:col-span-9 space-y-4">
          {notice && (
            <div className="px-4 py-3 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] text-sm font-semibold text-[#0f766e] flex items-center justify-between">
              <span>{notice}</span>
              <button type="button" onClick={() => setNotice('')} className="cursor-pointer">
                <X size={16} />
              </button>
            </div>
          )}

          {loadError && (
            <div className="px-4 py-3.5 rounded-2xl bg-red-50 border border-red-200 text-sm text-[#dc2626] flex flex-wrap items-center justify-between gap-3">
              <span className="font-semibold inline-flex items-center gap-2">
                <AlertTriangle size={16} /> {loadError}
              </span>
              <button
                type="button"
                onClick={loadWorkspace}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-red-200 text-xs font-bold text-[#dc2626] hover:bg-red-100 cursor-pointer"
              >
                <RefreshCw size={13} /> Thử lại
              </button>
            </div>
          )}

          {loading ? (
            <div className="bg-white rounded-3xl border border-slate-200 p-16 flex flex-col items-center gap-3 text-[#64748b]">
              <Loader2 size={26} className="animate-spin text-[#0f766e]" />
              <span className="text-sm font-medium">Đang tải dữ liệu của bạn...</span>
            </div>
          ) : activeSection === 'matches' ? (
            <div className="space-y-4">
              {/* Header + 2-way badge */}
              <div className="bg-white rounded-3xl border border-slate-200 p-5 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h1 className="text-xl font-extrabold text-[#0d1c2e]">
                    Yêu cầu nhận / trả đồ
                  </h1>
                  <p className="text-xs text-[#64748b] mt-0.5">
                    Chỉ hiển thị các giao dịch đã có người mất gửi đặc điểm xác minh. Để xem gợi ý
                    khớp AI cho đồ bạn báo mất, hãy bấm trực tiếp vào từng bài ở mục{' '}
                    <button
                      type="button"
                      onClick={() => setActiveSection('posts')}
                      className="font-bold text-[#0f766e] underline cursor-pointer"
                    >
                      Tin đã đăng của tôi
                    </button>
                    .
                  </p>
                </div>
                <div className="px-3.5 py-2 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] text-right">
                  <div className="text-[10px] font-bold uppercase text-[#64748b]">
                    Độ an toàn xác thực
                  </div>
                  <div className="text-xs font-extrabold text-[#0f766e]">100% Bảo mật 2 chiều</div>
                </div>
              </div>

              {/* Role Split Tabs: Người mất xin nhận đồ vs Đồ tôi đã gửi xác minh */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setClaimRoleTab('found');
                    setMatchStatusFilter('all');
                  }}
                  className={`px-4 py-3 rounded-2xl text-left border transition-all cursor-pointer ${
                    claimRoleTab === 'found'
                      ? 'bg-[#0f766e] text-white border-[#0f766e] shadow-sm'
                      : 'bg-white text-[#0d1c2e] border-slate-200 hover:border-[#0f766e]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-extrabold inline-flex items-center gap-1.5">
                      <Bell size={15} /> Người mất xin nhận đồ
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-xs font-extrabold ${
                        claimRoleTab === 'found'
                          ? 'bg-white/20 text-white'
                          : 'bg-slate-100 text-[#0d1c2e]'
                      }`}
                    >
                      {incomingClaims.length}
                    </span>
                  </div>
                  <p
                    className={`text-[11px] mt-1 ${
                      claimRoleTab === 'found' ? 'text-teal-50' : 'text-[#64748b]'
                    }`}
                  >
                    Yêu cầu gửi tới các bài Nhặt được của bạn để đối chiếu &amp; duyệt mở SĐT
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setClaimRoleTab('lost');
                    setMatchStatusFilter('all');
                  }}
                  className={`px-4 py-3 rounded-2xl text-left border transition-all cursor-pointer ${
                    claimRoleTab === 'lost'
                      ? 'bg-[#0f766e] text-white border-[#0f766e] shadow-sm'
                      : 'bg-white text-[#0d1c2e] border-slate-200 hover:border-[#0f766e]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-extrabold inline-flex items-center gap-1.5">
                      <Handshake size={15} /> Đồ tôi đã gửi xác minh
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-xs font-extrabold ${
                        claimRoleTab === 'lost'
                          ? 'bg-white/20 text-white'
                          : 'bg-slate-100 text-[#0d1c2e]'
                      }`}
                    >
                      {sentClaims.length}
                    </span>
                  </div>
                  <p
                    className={`text-[11px] mt-1 ${
                      claimRoleTab === 'lost' ? 'text-teal-50' : 'text-[#64748b]'
                    }`}
                  >
                    Các món bạn đã gửi đặc điểm xác minh (đang chờ người nhặt duyệt / đã mở SĐT)
                  </p>
                </button>
              </div>

              {/* Status Filter Pills */}
              <div className="flex flex-wrap gap-2">
                {[
                  { id: 'all', label: `Tất cả (${roleMatches.length})` },
                  {
                    id: 'pending',
                    label:
                      claimRoleTab === 'found'
                        ? `Chờ bạn duyệt (${roleMatches.filter((m) => m.status === 'pending').length})`
                        : `Chờ người nhặt duyệt (${roleMatches.filter((m) => m.status === 'pending').length})`,
                  },
                  {
                    id: 'confirmed',
                    label: `Đang hẹn trả (${roleMatches.filter((m) => m.status === 'confirmed' && !isMatchResolved(m)).length})`,
                  },
                  {
                    id: 'resolved',
                    label: `Đã bàn giao xong (${roleMatches.filter((m) => isMatchResolved(m)).length})`,
                  },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setMatchStatusFilter(tab.id)}
                    className={`px-3.5 py-2 rounded-xl text-xs font-bold border cursor-pointer ${
                      matchStatusFilter === tab.id
                        ? 'bg-[#0f766e] text-white border-[#0f766e]'
                        : 'bg-white text-[#475569] border-slate-200 hover:border-[#0f766e]'
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {filteredMatches.length === 0 ? (
                <div className="bg-white rounded-3xl border border-slate-200 p-12 text-center text-sm text-[#64748b] space-y-2">
                  <div>
                    {claimRoleTab === 'found'
                      ? 'Chưa có người mất nào gửi yêu cầu xác minh tới các bài Nhặt được của bạn.'
                      : 'Bạn chưa gửi yêu cầu xác minh cho món đồ nào.'}
                  </div>
                  {claimRoleTab === 'lost' && (
                    <div className="text-xs">
                      Hãy vào mục{' '}
                      <button
                        type="button"
                        onClick={() => setActiveSection('posts')}
                        className="font-bold text-[#0f766e] underline cursor-pointer"
                      >
                        Tin đã đăng của tôi
                      </button>{' '}
                      và bấm vào bài Báo mất để xem các gợi ý khớp AI.
                    </div>
                  )}
                </div>
              ) : (
                <div className="space-y-4">
                  {filteredMatches.map((m) => {
                    const cp = m.counterpart_post;
                    const isMyFoundPost = m.my_post_type === 'found';
                    const isConfirmed = m.status === 'confirmed';
                    const isHandoverResolved = isMatchResolved(m);
                    const isRejected = m.status === 'rejected';
                    const isHighlighted = Boolean(targetMatchId && m.match_id === targetMatchId);
                    return (
                      <div
                        key={m.match_id}
                        id={`match-card-${m.match_id}`}
                        className={`rounded-3xl border p-5 space-y-4 transition-shadow ${
                          isHighlighted
                            ? 'ring-2 ring-[#0f766e] shadow-md'
                            : ''
                        } ${
                          isHandoverResolved
                            ? 'bg-emerald-50/40 border-emerald-200'
                            : 'bg-white border-slate-200'
                        }`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="flex items-start gap-3.5">
                            {cp.primary_image_url && (
                              <div className="w-16 h-16 rounded-2xl overflow-hidden border border-slate-200 shrink-0">
                                <SafeImage
                                  src={cp.primary_image_url}
                                  alt={cp.title}
                                  className="w-full h-full object-cover"
                                  fallbackText=""
                                  iconSize={14}
                                />
                              </div>
                            )}
                            <div>
                              <div className="flex flex-wrap items-center gap-2 mb-1">
                                <span
                                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-extrabold uppercase ${
                                    isHandoverResolved
                                      ? 'bg-emerald-600 text-white'
                                      : isConfirmed
                                        ? 'bg-emerald-100 text-emerald-800'
                                        : isRejected
                                          ? 'bg-slate-100 text-slate-600'
                                          : 'bg-amber-100 text-amber-800'
                                  }`}
                                >
                                  {isHandoverResolved
                                    ? '✓ Đã bàn giao thành công'
                                    : isConfirmed
                                      ? 'Đã xác nhận • Đang hẹn trả đồ'
                                      : isRejected
                                        ? 'Đã từ chối'
                                        : m.my_confirmed
                                          ? 'Bạn đã xác nhận • Chờ đối phương'
                                          : isMyFoundPost
                                            ? 'Yêu cầu nhận đồ • Chờ bạn duyệt'
                                            : 'Gợi ý AI • Chờ bạn xác minh'}
                                </span>
                                <span
                                  className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                                    isMyFoundPost
                                      ? 'bg-indigo-50 text-indigo-700'
                                      : 'bg-[#f0fdfa] text-[#0f766e]'
                                  }`}
                                >
                                  {isMyFoundPost
                                    ? 'Người mất gửi xác minh'
                                    : `Khớp AI ${formatPercent(m.total_score)}`}
                                </span>
                                <span className="text-xs text-[#64748b]">
                                  {formatShortCode(cp.id)} • {formatRelativeTime(m.created_at)}
                                </span>
                              </div>

                              <Link
                                to={`/posts/${cp.id}`}
                                className="text-base font-extrabold text-[#0d1c2e] hover:text-[#0f766e]"
                              >
                                {cp.title}
                              </Link>
                              <div className="text-xs text-[#64748b] mt-0.5">
                                Khớp với bài của bạn:{' '}
                                <Link
                                  to={`/posts/${m.my_post_id}`}
                                  className="font-bold text-[#3e4947] underline"
                                >
                                  {m.my_post_title}
                                </Link>
                              </div>
                            </div>
                          </div>
                        </div>

                        {m.verification_note && (
                          <div className="p-3.5 rounded-2xl bg-slate-50 border border-slate-200 text-xs text-[#0d1c2e]">
                            <div className="font-bold text-[#64748b] mb-1">
                              Đặc điểm bí mật cung cấp để đối soát:
                            </div>
                            “{m.verification_note}”
                          </div>
                        )}

                        {m.contact_unlocked && m.counterpart_contact && (
                          <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200 space-y-2">
                            <div className="text-xs font-extrabold text-emerald-800 flex items-center gap-1.5">
                              <ShieldCheck size={15} /> Thông tin liên hệ đã được mở khóa cho hai bên:
                            </div>
                            <div className="flex flex-wrap items-center gap-3 text-sm">
                              <span className="font-bold text-[#0d1c2e]">
                                {m.counterpart_contact.full_name}
                              </span>
                              {m.counterpart_contact.phone && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    handleCopyPhone(m.match_id, m.counterpart_contact.phone)
                                  }
                                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-white border border-emerald-300 text-xs font-extrabold text-emerald-900 cursor-pointer"
                                >
                                  <Phone size={13} /> {m.counterpart_contact.phone}
                                  {copiedKey === m.match_id ? (
                                    <span className="text-emerald-700">✓ Đã sao chép</span>
                                  ) : (
                                    <Copy size={12} />
                                  )}
                                </button>
                              )}
                              {m.counterpart_contact.email && (
                                <a
                                  href={`mailto:${m.counterpart_contact.email}`}
                                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-white border border-emerald-300 text-xs font-bold text-emerald-900"
                                >
                                  <Mail size={13} /> {m.counterpart_contact.email}
                                </a>
                              )}
                            </div>
                          </div>
                        )}

                        {!isRejected &&
                          (isHandoverResolved ? (
                            <div className="pt-2 border-t border-emerald-200 flex items-center gap-2 text-xs font-bold text-emerald-800">
                              <CheckCircle2 size={15} className="text-emerald-600 shrink-0" />
                              Hai bên đã hoàn tất bàn giao đồ — cả hai bài đăng đã chuyển sang trạng
                              thái Đã trao trả.
                            </div>
                          ) : m.my_post_status !== 'active' || cp.status !== 'active' ? (
                            <div className="pt-2 border-t border-slate-100 flex items-center gap-2 text-xs font-semibold text-[#64748b]">
                              <Lock size={14} className="shrink-0" />
                              Một trong hai bài đăng không còn hoạt động nên không thể tiếp tục xác
                              nhận hoặc bàn giao.
                            </div>
                          ) : (
                            <div className="flex flex-wrap items-center gap-2.5 pt-2 border-t border-slate-100">
                              {!isConfirmed && !m.my_confirmed && (
                                <button
                                  type="button"
                                  disabled={actionBusyId === m.match_id}
                                  onClick={() => {
                                    if (isMyFoundPost) {
                                      handleDirectApproveClaim(m.match_id);
                                    } else {
                                      setConfirmModalError('');
                                      setConfirmingMatch(m);
                                    }
                                  }}
                                  className="px-4 py-2 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                                >
                                  <CheckCircle2 size={14} />{' '}
                                  {isMyFoundPost
                                    ? 'Xác nhận đúng chủ — Mở khóa liên hệ'
                                    : 'Đây là đồ của tôi — Gửi xác minh'}
                                </button>
                              )}
                              {isConfirmed && (
                                <button
                                  type="button"
                                  disabled={actionBusyId === m.match_id}
                                  onClick={() => handleResolveMatch(m.match_id)}
                                  className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                                >
                                  <CheckCircle2 size={14} /> Đã trả đồ — Xác nhận bàn giao xong
                                </button>
                              )}
                              <button
                                type="button"
                                disabled={actionBusyId === m.match_id}
                                onClick={() => {
                                  if (
                                    isConfirmed &&
                                    !window.confirm(
                                      'Bạn chắc chắn muốn hủy ghép cặp này vì không đúng đồ?'
                                    )
                                  ) {
                                    return;
                                  }
                                  handleRejectMatch(m.match_id);
                                }}
                                className="px-4 py-2 rounded-xl border border-slate-200 hover:border-red-300 hover:text-[#dc2626] disabled:opacity-60 text-xs font-bold text-[#475569] inline-flex items-center gap-1 cursor-pointer"
                              >
                                <XCircle size={14} />{' '}
                                {isConfirmed ? 'Hủy khớp (không đúng đồ)' : 'Từ chối'}
                              </button>
                            </div>
                          ))}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          ) : activeSection === 'notifications' ? (
            <div className="space-y-4">
              <div className="bg-white rounded-3xl border border-slate-200 p-5 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h1 className="text-xl font-extrabold text-[#0d1c2e]">
                    Thông báo ({notifTotal})
                  </h1>
                  <p className="text-xs text-[#64748b] mt-0.5">
                    Cập nhật gợi ý khớp AI mới, yêu cầu đối soát, đồng ý/từ chối và kiểm duyệt bài
                    đăng.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="inline-flex rounded-xl bg-slate-100 p-1">
                    <button
                      type="button"
                      onClick={() => {
                        setNotifFilter('all');
                        setNotifPage(0);
                      }}
                      className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer ${
                        notifFilter === 'all'
                          ? 'bg-white text-[#0d1c2e] shadow-xs'
                          : 'text-[#64748b] hover:text-[#0d1c2e]'
                      }`}
                    >
                      Tất cả
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setNotifFilter('unread');
                        setNotifPage(0);
                      }}
                      className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer ${
                        notifFilter === 'unread'
                          ? 'bg-white text-[#0f766e] shadow-xs'
                          : 'text-[#64748b] hover:text-[#0d1c2e]'
                      }`}
                    >
                      Chưa đọc ({notifUnreadCount})
                    </button>
                  </div>
                  {notifUnreadCount > 0 && (
                    <button
                      type="button"
                      onClick={handleMarkAllNotifsRead}
                      disabled={notifBusyAll}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#f0fdfa] border border-[#99f6e4] text-xs font-bold text-[#0f766e] hover:bg-[#ccfbf1] disabled:opacity-50 cursor-pointer"
                    >
                      <CheckCheck size={14} /> Đánh dấu tất cả đã đọc
                    </button>
                  )}
                </div>
              </div>

              {notifLoading ? (
                <div className="py-16 flex flex-col items-center justify-center gap-2 text-[#64748b]">
                  <Loader2 size={24} className="animate-spin text-[#0f766e]" />
                  <span className="text-xs font-medium">Đang tải thông báo...</span>
                </div>
              ) : notifications.length === 0 ? (
                <div className="bg-white rounded-3xl border border-slate-200 p-12 text-center space-y-2">
                  <Bell size={28} className="mx-auto text-slate-300" />
                  <div className="text-sm font-bold text-[#334155]">
                    {notifFilter === 'unread'
                      ? 'Bạn đã đọc hết tất cả thông báo!'
                      : 'Chưa có thông báo nào'}
                  </div>
                  <p className="text-xs text-[#64748b]">
                    Mọi gợi ý AI mới, yêu cầu đối soát và phản hồi trao trả sẽ hiển thị tại đây.
                  </p>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {notifications.map((item) => {
                    const { Icon, bg, label } = getNotificationMeta(item.type);
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => handleNotificationClick(item)}
                        className={`w-full text-left rounded-2xl border p-4 flex items-start gap-3.5 transition-all cursor-pointer ${
                          item.is_read
                            ? 'bg-white border-slate-200 hover:border-slate-300'
                            : 'bg-[#f0fdfa]/80 border-[#99f6e4] hover:bg-[#f0fdfa] shadow-xs'
                        }`}
                      >
                        <div
                          className={`w-10 h-10 rounded-xl shrink-0 flex items-center justify-center ${bg}`}
                        >
                          <Icon size={18} />
                        </div>
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] font-bold text-[#475569]">
                                {label}
                              </span>
                              <span
                                className={`text-sm truncate ${
                                  item.is_read
                                    ? 'font-semibold text-[#334155]'
                                    : 'font-extrabold text-[#0d1c2e]'
                                }`}
                              >
                                {item.title}
                              </span>
                            </div>
                            <div className="flex items-center gap-2 shrink-0">
                              <span className="text-[11px] text-[#64748b]">
                                {formatRelativeTime(item.created_at)}
                              </span>
                              {!item.is_read && (
                                <span className="w-2.5 h-2.5 rounded-full bg-[#0f766e]" />
                              )}
                            </div>
                          </div>
                          <p className="text-xs text-[#475569] leading-relaxed">{item.message}</p>
                        </div>
                      </button>
                    );
                  })}

                  {notifTotal > NOTIFS_PAGE_SIZE && (
                    <div className="flex items-center justify-between pt-2">
                      <span className="text-xs text-[#64748b]">
                        Trang {notifPage + 1} / {Math.max(1, Math.ceil(notifTotal / NOTIFS_PAGE_SIZE))}
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={notifPage === 0}
                          onClick={() => setNotifPage((p) => Math.max(0, p - 1))}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs font-bold text-[#334155] disabled:opacity-40 cursor-pointer"
                        >
                          <ChevronLeft size={14} /> Trước
                        </button>
                        <button
                          type="button"
                          disabled={(notifPage + 1) * NOTIFS_PAGE_SIZE >= notifTotal}
                          onClick={() => setNotifPage((p) => p + 1)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs font-bold text-[#334155] disabled:opacity-40 cursor-pointer"
                        >
                          Sau <ChevronRight size={14} />
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : activeSection === 'posts' ? (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <h1 className="text-xl font-extrabold text-[#0d1c2e]">
                  Tin đã đăng của tôi ({postsTotal})
                </h1>
                <Link
                  to="/posts/new"
                  className="px-4 py-2 rounded-xl bg-[#0f766e] text-white text-xs font-bold"
                >
                  + Đăng tin mới
                </Link>
              </div>

              {myPosts.length === 0 ? (
                <div className="bg-white rounded-3xl border border-slate-200 p-12 text-center text-sm text-[#64748b]">
                  Bạn chưa đăng tin nào.
                </div>
              ) : (
                <div className="space-y-3">
                  {myPosts.map((p) => (
                    <div
                      key={p.id}
                      className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4"
                    >
                      <div className="flex items-center gap-3.5 min-w-0">
                        {p.primary_image_url && (
                          <div className="w-16 h-16 rounded-xl overflow-hidden border border-slate-200 shrink-0">
                            <SafeImage
                              src={p.primary_image_url}
                              alt={p.title}
                              className="w-full h-full object-cover"
                              fallbackText=""
                              iconSize={14}
                            />
                          </div>
                        )}
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2 mb-1">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase text-white ${
                                p.post_type === 'lost' ? 'bg-[#dc2626]' : 'bg-[#0f766e]'
                              }`}
                            >
                              {p.post_type === 'lost' ? 'Báo mất' : 'Nhặt được'}
                            </span>
                            <span className="text-[11px] font-bold text-[#64748b]">
                              {POST_STATUS_LABELS[p.status]} • {formatRelativeTime(p.created_at)}
                            </span>
                            {p.post_type === 'lost' && p.ai_match_count > 0 && (
                              <Link
                                to={`/posts/${p.id}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#f0fdfa] border border-[#99f6e4] text-[11px] font-bold text-[#0f766e] hover:bg-[#ccfbf1]"
                              >
                                <Sparkles size={11} /> {p.ai_match_count} gợi ý AI
                              </Link>
                            )}
                            {p.post_type === 'found' && p.claim_request_count > 0 && (
                              <Link
                                to={`/posts/${p.id}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-100 border border-amber-300 text-[11px] font-extrabold text-amber-900 hover:bg-amber-200"
                              >
                                <Bell size={11} /> {p.claim_request_count} yêu cầu nhận đồ
                              </Link>
                            )}
                            {p.post_type === 'lost' && p.claim_request_count > 0 && (
                              <Link
                                to={`/posts/${p.id}`}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50 border border-indigo-200 text-[11px] font-bold text-indigo-700 hover:bg-indigo-100"
                              >
                                <Handshake size={11} /> {p.claim_request_count} đã gửi xác minh
                              </Link>
                            )}
                          </div>
                          <Link
                            to={`/posts/${p.id}`}
                            className="text-sm font-bold text-[#0d1c2e] hover:text-[#0f766e] line-clamp-1"
                          >
                            {p.title}
                          </Link>
                          <div className="text-xs text-[#64748b] truncate">
                            {p.location_name || 'Chưa có địa điểm'}
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        {p.status === 'closed' ? (
                          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-100 text-slate-600 border border-slate-200 text-xs font-bold">
                            <Lock size={12} /> Đã bị đóng / ẩn
                          </span>
                        ) : (
                          <>
                            {p.status === 'active' ? (
                              <button
                                type="button"
                                disabled={actionBusyId === p.id}
                                onClick={() => handleChangePostStatus(p.id, 'resolved')}
                                className="px-3 py-1.5 rounded-xl bg-emerald-50 text-emerald-700 border border-emerald-200 disabled:opacity-50 text-xs font-bold cursor-pointer"
                              >
                                Đánh dấu đã trả
                              </button>
                            ) : p.has_confirmed_handover ||
                              handoverResolvedPostIds.has(String(p.id)) ? (
                              <span className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-50 text-emerald-700 border border-emerald-200 text-xs font-bold">
                                <CheckCircle2 size={12} /> Đã bàn giao xong
                              </span>
                            ) : (
                              <button
                                type="button"
                                disabled={actionBusyId === p.id}
                                onClick={() => handleChangePostStatus(p.id, 'active')}
                                className="px-3 py-1.5 rounded-xl bg-[#f0fdfa] text-[#0f766e] border border-[#99f6e4] disabled:opacity-50 text-xs font-bold cursor-pointer"
                              >
                                Mở lại tin
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={actionBusyId === p.id}
                              onClick={() => {
                                setEditModalError('');
                                setEditingPost(p);
                                setEditTitle(p.title);
                                setEditDesc(p.description || '');
                                setEditLocation(p.location_name || '');
                              }}
                              className="p-2 rounded-xl border border-slate-200 text-[#475569] hover:text-[#0f766e] disabled:opacity-50 cursor-pointer"
                              title="Chỉnh sửa"
                            >
                              <Edit3 size={15} />
                            </button>
                            <button
                              type="button"
                              disabled={actionBusyId === p.id}
                              onClick={() => handleDeletePost(p.id)}
                              className="p-2 rounded-xl border border-slate-200 text-[#475569] hover:text-[#dc2626] disabled:opacity-50 cursor-pointer"
                              title="Xóa bài"
                            >
                              <Trash2 size={15} />
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  ))}

                  {postsTotal > POSTS_PAGE_SIZE && (
                    <div className="flex items-center justify-between pt-2">
                      <span className="text-xs text-[#64748b]">
                        Trang {postsPage + 1} / {Math.max(1, Math.ceil(postsTotal / POSTS_PAGE_SIZE))}
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={postsPage === 0 || loading}
                          onClick={() => setPostsPage((prev) => Math.max(0, prev - 1))}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-bold text-[#3e4947] disabled:opacity-40 cursor-pointer"
                        >
                          <ChevronLeft size={14} /> Trước
                        </button>
                        <button
                          type="button"
                          disabled={(postsPage + 1) * POSTS_PAGE_SIZE >= postsTotal || loading}
                          onClick={() => setPostsPage((prev) => prev + 1)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-bold text-[#3e4947] disabled:opacity-40 cursor-pointer"
                        >
                          Sau <ChevronRight size={14} />
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {/* Profile Form */}
              <form
                onSubmit={handleSaveProfile}
                className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4"
              >
                <h2 className="text-base font-extrabold text-[#0d1c2e]">Thông tin hồ sơ</h2>
                <div>
                  <label className="block text-xs font-bold text-[#3e4947] mb-1">Họ và tên</label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    maxLength={120}
                    value={profileName}
                    onChange={(e) =>
                      setProfileDraft({
                        userId: user?.id ?? null,
                        name: e.target.value,
                        phone: profileDraft.userId === user?.id ? profileDraft.phone : null,
                      })
                    }
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-[#3e4947] mb-1">
                    Số điện thoại / Zalo (ẩn mặc định)
                  </label>
                  <input
                    type="tel"
                    maxLength={30}
                    value={profilePhone}
                    onChange={(e) =>
                      setProfileDraft({
                        userId: user?.id ?? null,
                        name: profileDraft.userId === user?.id ? profileDraft.name : null,
                        phone: e.target.value,
                      })
                    }
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  disabled={busy}
                  className="px-5 py-2.5 rounded-xl bg-[#0f766e] text-white text-xs font-bold cursor-pointer"
                >
                  Lưu thay đổi
                </button>
              </form>

              {/* Change Password Form */}
              <form
                onSubmit={handleChangePassword}
                className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4"
              >
                <h2 className="text-base font-extrabold text-[#0d1c2e]">Đổi mật khẩu</h2>
                <div>
                  <label className="block text-xs font-bold text-[#3e4947] mb-1">
                    Mật khẩu hiện tại
                  </label>
                  <input
                    type="password"
                    required
                    value={currPw}
                    onChange={(e) => setCurrPw(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-[#3e4947] mb-1">
                    Mật khẩu mới (tối thiểu 6 ký tự)
                  </label>
                  <input
                    type="password"
                    required
                    minLength={6}
                    maxLength={128}
                    value={newPw}
                    onChange={(e) => setNewPw(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  disabled={busy}
                  className="px-5 py-2.5 rounded-xl bg-[#0d1c2e] text-white text-xs font-bold cursor-pointer"
                >
                  Cập nhật mật khẩu
                </button>
              </form>
            </div>
          )}
        </section>
      </div>

      {/* Edit Post Modal */}
      <Modal
        open={Boolean(editingPost)}
        onClose={() => {
          setEditingPost(null);
          setEditModalError('');
        }}
        title="Chỉnh sửa bài đăng"
      >
        {editModalError && (
          <div className="px-3.5 py-2.5 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626]">
            {editModalError}
          </div>
        )}
        <form onSubmit={handleSaveEditPost} className="space-y-4">
          <div>
            <label className="block text-xs font-bold mb-1">Tiêu đề</label>
            <input
              type="text"
              required
              minLength={3}
              maxLength={255}
              value={editTitle}
              onChange={(e) => setEditTitle(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-bold mb-1">Địa điểm</label>
            <input
              type="text"
              value={editLocation}
              onChange={(e) => setEditLocation(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-bold mb-1">Mô tả</label>
            <textarea
              rows={3}
              maxLength={1000}
              value={editDesc}
              onChange={(e) => setEditDesc(e.target.value)}
              className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setEditingPost(null);
                setEditModalError('');
              }}
              className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={busy}
              className="px-5 py-2 rounded-xl bg-[#0f766e] disabled:opacity-60 text-white text-xs font-bold cursor-pointer"
            >
              Lưu bài đăng
            </button>
          </div>
        </form>
      </Modal>

      {/* Confirm Match Note Modal */}
      <Modal
        open={Boolean(confirmingMatch)}
        onClose={() => {
          setConfirmingMatch(null);
          setConfirmModalError('');
        }}
        title="Xác nhận khớp 2 chiều"
      >
        {confirmModalError && (
          <div className="px-3.5 py-2.5 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626]">
            {confirmModalError}
          </div>
        )}
        <form onSubmit={handleConfirmMatchSubmit} className="space-y-4">
          <p className="text-xs text-[#64748b]">
            Nhập ghi chú hoặc đặc điểm bí mật để đối phương đối soát (có thể để trống nếu bạn đang
            duyệt yêu cầu đã có mô tả).
          </p>
          <textarea
            rows={3}
            maxLength={1000}
            value={verifyNote}
            onChange={(e) => setVerifyNote(e.target.value)}
            placeholder="Đặc điểm bí mật đối soát..."
            className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setConfirmingMatch(null);
                setConfirmModalError('');
              }}
              className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={actionBusyId === confirmingMatch?.match_id}
              className="px-5 py-2 rounded-xl bg-[#0f766e] disabled:opacity-60 text-white text-xs font-bold cursor-pointer"
            >
              Xác nhận khớp
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

export default MyPostsPage;
