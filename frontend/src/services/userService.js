import { API_URL, apiFetch, authHeaders, extractErrorMessage } from './api';

export const createUser = async (userData) => {
  const response = await apiFetch(`${API_URL}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ first_name: userData.nombre, last_name: userData.apellido, email: userData.email, password: userData.password, accepted_terms: userData.acceptedTerms === true }),
  });
  const data = await response.json().catch(() => null);

  if (!response.ok) {
    const message = response.status === 409 ? 'Ese correo ya tiene una cuenta. Inicia sesión.'
      : response.status === 429 ? 'Demasiados intentos. Espera unos minutos e inténtalo de nuevo.'
        : extractErrorMessage(data, 'Error al crear el usuario');
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return data; // { registration_id, email, ... }: la cuenta aún no existe
};

export const getUser = async (userId) => {
  const response = await apiFetch(`${API_URL}/users/me`, { headers: authHeaders() });
  return await response.json();
};

export const updateUser = async (viejoUsuario, userData) => {
  // Only send what changed. The account e-mail cannot be changed.
  const body = { first_name: userData.nombre, last_name: userData.apellido };
  if (userData.password) body.password = userData.password;
  if (userData.currentPassword) body.current_password = userData.currentPassword;

  const response = await apiFetch(`${API_URL}/users/me`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(extractErrorMessage(data, 'Error al guardar los cambios'));
    error.status = response.status;
    throw error;
  }
  return data;
};
