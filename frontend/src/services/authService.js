// src/services/authService.js
import axios from 'axios';
import { API_URL, extractErrorMessage } from './api';

const storeSession = (data) => {
  const userData = {
    id: data.user.id,
    nombre: data.user.first_name,
    apellido: data.user.last_name,
    correo: data.user.email,
    rol: data.user.role,
    // Sessions stored before this flag existed have none: assume a password.
    tienePassword: data.user.has_password !== false,
    // Missing flag (old sessions) counts as verified.
    emailVerificado: data.user.email_verified !== false,
  };
  localStorage.setItem('token', data.access_token);
  localStorage.setItem('user', JSON.stringify(userData));
};

const login = async (credentials) => {
  try {
    const response = await axios.post(`${API_URL}/auth/login`, { email: credentials.email, password: credentials.password });
    storeSession(response.data);
    return response.data;
  } catch (error) {
    throw new Error(extractErrorMessage(error.response?.data, 'Credenciales incorrectas'));
  }
};

const loginWithGoogle = async (credential, acceptedTerms = false) => {
  try {
    const response = await axios.post(`${API_URL}/auth/google`, { credential, accepted_terms: Boolean(acceptedTerms) });
    storeSession(response.data);
    return response.data;
  } catch (error) {
    const failure = new Error(extractErrorMessage(error.response?.data, 'No pudimos iniciar sesión con Google. Intenta de nuevo.'));
    const detail = error.response?.data?.detail;
    if (error.response?.status === 400 && detail && typeof detail === 'object' && detail.code) failure.code = detail.code;
    throw failure;
  }
};

// Segundo paso del registro: crea la cuenta e inicia sesión.
const confirmRegistration = async (registrationId, code) => {
  try {
    const response = await axios.post(`${API_URL}/auth/register/confirm`, { registration_id: registrationId, code });
    storeSession(response.data);
    return response.data;
  } catch (error) {
    const status = error.response?.status;
    const detail = error.response?.data?.detail;
    const failure = new Error(
      status === 429
        ? 'Demasiados intentos. Espera unos minutos e inténtalo de nuevo.'
        : extractErrorMessage(error.response?.data, 'No pudimos confirmar el código. Revisa tu conexión e intenta de nuevo.')
    );
    failure.status = status;
    failure.code = detail?.code;
    failure.attemptsLeft = detail?.attempts_left;
    throw failure;
  }
};

const logout = () => {
  localStorage.removeItem('token');
  localStorage.removeItem('user');
};

const getCurrentUser = () => {
  return JSON.parse(localStorage.getItem('user'));
};

export default {
  login,
  loginWithGoogle,
  confirmRegistration,
  logout,
  getCurrentUser
};
