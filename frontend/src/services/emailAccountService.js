import { API_URL, apiFetch, extractErrorMessage } from './api';

const post = async (path, body, fallback) => {
  const response = await apiFetch(`${API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(
      response.status === 429
        ? 'Demasiados intentos. Espera unos minutos e inténtalo de nuevo.'
        : extractErrorMessage(data, fallback)
    );
    error.status = response.status;
    error.code = data?.detail?.code;
    throw error;
  }
  return data;
};

export const resendRegistrationCode = (registrationId) =>
  post('/auth/register/resend', { registration_id: registrationId }, 'No pudimos reenviar el código. Intenta de nuevo.');

export const forgotPassword = (email) =>
  post('/auth/forgot-password', { email }, 'No pudimos procesar tu solicitud. Intenta de nuevo.');

export const resetPassword = (token, password) =>
  post('/auth/reset-password', { token, password }, 'El enlace no es válido o ya expiró.');
