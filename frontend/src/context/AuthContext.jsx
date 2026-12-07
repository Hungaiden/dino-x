import React, { useCallback, useEffect, useState } from 'react';
import {
  AUTH_TOKEN_KEY,
  AUTH_UNAUTHORIZED_EVENT,
  getCurrentUser,
  loginUser,
  registerUser,
  updateProfile as updateProfileApi,
} from '../api/client';
import { AuthContext } from './useAuth';

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(() => Boolean(localStorage.getItem(AUTH_TOKEN_KEY)));

  const refreshMe = useCallback(async () => {
    const token = localStorage.getItem(AUTH_TOKEN_KEY);
    if (!token) {
      setUser(null);
      setLoading(false);
      return null;
    }
    try {
      const me = await getCurrentUser();
      if (localStorage.getItem(AUTH_TOKEN_KEY) !== token) {
        return null;
      }
      setUser(me);
      return me;
    } catch (err) {
      if (err?.response?.status === 401 && localStorage.getItem(AUTH_TOKEN_KEY) === token) {
        localStorage.removeItem(AUTH_TOKEN_KEY);
        setUser(null);
      }
      return null;
    } finally {
      if (localStorage.getItem(AUTH_TOKEN_KEY) === token || !localStorage.getItem(AUTH_TOKEN_KEY)) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    const token = localStorage.getItem(AUTH_TOKEN_KEY);
    if (!token) return undefined;

    getCurrentUser()
      .then((me) => {
        if (active && localStorage.getItem(AUTH_TOKEN_KEY) === token) {
          setUser(me);
        }
      })
      .catch((err) => {
        if (err?.response?.status === 401 && localStorage.getItem(AUTH_TOKEN_KEY) === token) {
          localStorage.removeItem(AUTH_TOKEN_KEY);
          if (active) setUser(null);
        }
      })
      .finally(() => {
        if (active && localStorage.getItem(AUTH_TOKEN_KEY) === token) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const handleUnauthorized = () => {
      setUser(null);
      setLoading(false);
    };
    const handleStorageChange = (event) => {
      if (event.key === null) {
        setUser(null);
        setLoading(false);
        return;
      }
      if (event.key !== AUTH_TOKEN_KEY) return;
      if (!event.newValue) {
        setUser(null);
        setLoading(false);
      } else {
        refreshMe();
      }
    };
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized);
    window.addEventListener('storage', handleStorageChange);
    return () => {
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized);
      window.removeEventListener('storage', handleStorageChange);
    };
  }, [refreshMe]);

  const login = useCallback(async (email, password) => {
    const res = await loginUser({ email, password });
    localStorage.setItem(AUTH_TOKEN_KEY, res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const register = useCallback(async ({ email, password, full_name, phone }) => {
    const res = await registerUser({ email, password, full_name, phone: phone || null });
    localStorage.setItem(AUTH_TOKEN_KEY, res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem(AUTH_TOKEN_KEY);
    setUser(null);
  }, []);

  const updateProfile = useCallback(async (payload) => {
    const updated = await updateProfileApi(payload);
    setUser(updated);
    return updated;
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isAuthenticated: Boolean(user),
        isAdmin: user?.role === 'admin',
        login,
        register,
        logout,
        refreshMe,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};
