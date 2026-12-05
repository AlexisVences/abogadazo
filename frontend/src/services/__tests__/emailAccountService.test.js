import { resendRegistrationCode, forgotPassword, resetPassword } from '../emailAccountService';

const respuesta = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => {
    if (body === undefined) throw new Error('sin cuerpo');
    return body;
  },
});

beforeEach(() => {
  global.fetch = jest.fn();
  localStorage.setItem('token', 'tok');
});
afterEach(() => localStorage.clear());

test('resendRegistrationCode posts the registration id without auth header', async () => {
  fetch.mockResolvedValue(respuesta(202, {}));
  await resendRegistrationCode('reg-1');
  const [url, init] = fetch.mock.calls[0];
  expect(url).toMatch(/\/auth\/register\/resend$/);
  expect(JSON.parse(init.body)).toEqual({ registration_id: 'reg-1' });
  expect(init.headers.Authorization).toBeUndefined();
});

test('resendRegistrationCode keeps the server code and reports 429 clearly', async () => {
  fetch.mockResolvedValue(respuesta(400, { detail: { code: 'code_expired', message: 'Venció' } }));
  await expect(resendRegistrationCode('r')).rejects.toMatchObject({ message: 'Venció', code: 'code_expired', status: 400 });
  fetch.mockResolvedValue(respuesta(429, { detail: 'Too many' }));
  await expect(resendRegistrationCode('r')).rejects.toMatchObject({ status: 429, message: expect.stringMatching(/Demasiados intentos/) });
});

test('forgotPassword posts the email without auth header', async () => {
  fetch.mockResolvedValue(respuesta(202, {}));
  await forgotPassword('a@b.com');
  const [url, init] = fetch.mock.calls[0];
  expect(url).toMatch(/\/auth\/forgot-password$/);
  expect(JSON.parse(init.body)).toEqual({ email: 'a@b.com' });
  expect(init.headers.Authorization).toBeUndefined();
});

test('resetPassword posts token and password; 422 detail list is joined', async () => {
  fetch.mockResolvedValue(respuesta(200, {}));
  await resetPassword('t', 'Nueva123!');
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ token: 't', password: 'Nueva123!' });

  fetch.mockResolvedValue(respuesta(422, { detail: [{ msg: 'Muy corta' }, { msg: 'Sin número' }] }));
  await expect(resetPassword('t', 'x')).rejects.toMatchObject({ message: 'Muy corta, Sin número', status: 422 });
});

test('a network failure gives the Spanish connection message', async () => {
  fetch.mockRejectedValue(new TypeError('Failed to fetch'));
  await expect(forgotPassword('a@b.com')).rejects.toThrow(/No pudimos conectar/);
});
