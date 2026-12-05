import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import Singin from '../Singin';
import { createUser } from '../../services/userService';
import authService from '../../services/authService';
import { resendRegistrationCode } from '../../services/emailAccountService';
import { act } from 'react';

const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => ({
    Link: ({ to, children, ...rest }) => <a href={to} {...rest}>{children}</a>,
    useNavigate: () => mockNavigate,
}));
jest.mock('../../components/Navbar', () => () => null);
jest.mock('../../components/GoogleSignInButton', () => ({ __esModule: true, default: () => null, GOOGLE_CLIENT_ID: '' }));
jest.mock('../../services/authService', () => ({ __esModule: true, default: { confirmRegistration: jest.fn() } }));
jest.mock('../../services/emailAccountService', () => ({ resendRegistrationCode: jest.fn() }));
jest.mock('../../services/userService', () => ({ createUser: jest.fn() }));

const fill = () => {
    fireEvent.change(screen.getByLabelText('Nombre'), { target: { id: 'nombre', value: 'Ana' } });
    fireEvent.change(screen.getByLabelText('Apellido'), { target: { id: 'apellido', value: 'Pérez' } });
    fireEvent.change(screen.getByLabelText('Correo electrónico'), { target: { id: 'email', value: 'ana@correo.com' } });
    fireEvent.change(screen.getByLabelText('Contraseña'), { target: { id: 'password', value: 'secreta123' } });
    fireEvent.change(screen.getByLabelText('Confirmar contraseña'), { target: { id: 'confirmPassword', value: 'secreta123' } });
};
const submit = () => fireEvent.submit(screen.getByRole('button', { name: 'Crear cuenta' }).closest('form'));

beforeEach(() => {
    jest.clearAllMocks();
    sessionStorage.clear();
});

test('el checkbox de términos es obligatorio y muestra un error accesible', () => {
    render(<Singin />);
    fill();
    submit();
    expect(createUser).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(/aceptar los Términos de uso/);
    expect(screen.getByRole('checkbox')).toHaveAttribute('aria-invalid', 'true');
});

test('los enlaces apuntan a términos y aviso de privacidad con rel seguro', () => {
    render(<Singin />);
    const terminos = screen.getByRole('link', { name: 'Términos de uso' });
    const aviso = screen.getByRole('link', { name: 'Aviso de privacidad' });
    expect(terminos).toHaveAttribute('href', '/terminos');
    expect(aviso).toHaveAttribute('href', '/Aviso-legal');
    [terminos, aviso].forEach((a) => {
        expect(a).toHaveAttribute('target', '_blank');
        expect(a).toHaveAttribute('rel', 'noopener noreferrer');
    });
});

const fallo = (message, extra) => Object.assign(new Error(message), extra);

const irAlCodigo = async () => {
    createUser.mockResolvedValue({ registration_id: 'reg-1', email: 'ana@correo.com' });
    const vista = render(<Singin />);
    fill();
    fireEvent.click(screen.getByRole('checkbox', { name: /He leído y acepto/ }));
    submit();
    await screen.findByLabelText('Código de verificación');
    return vista;
};
const escribir = (valor) => fireEvent.change(screen.getByLabelText('Código de verificación'), { target: { value: valor } });
const confirmar = () => fireEvent.click(screen.getByRole('button', { name: 'Confirmar y crear cuenta' }));

test('al registrarse pide el código y todavía no hay cuenta ni sesión', async () => {
    await irAlCodigo();
    expect(createUser.mock.calls[0][0]).toMatchObject({ email: 'ana@correo.com', acceptedTerms: true });
    expect(screen.getByText('ana@correo.com')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Confirmar y crear cuenta' })).toBeDisabled();
    expect(authService.confirmRegistration).not.toHaveBeenCalled();
    expect(mockNavigate).not.toHaveBeenCalled();
    expect(JSON.parse(sessionStorage.getItem('registroPendiente'))).toEqual({ registrationId: 'reg-1', email: 'ana@correo.com' });
});

test('el código correcto crea la cuenta y entra a la aplicación', async () => {
    authService.confirmRegistration.mockResolvedValue({});
    await irAlCodigo();
    escribir('123 456');
    expect(screen.getByLabelText('Código de verificación')).toHaveValue('123456');
    confirmar();
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('/Bienvenida'));
    expect(authService.confirmRegistration).toHaveBeenCalledWith('reg-1', '123456');
    expect(sessionStorage.getItem('registroPendiente')).toBeNull();
});

test('un código equivocado muestra los intentos restantes y permite reintentar', async () => {
    authService.confirmRegistration.mockRejectedValue(fallo('El código no es correcto.', { status: 400, code: 'wrong_code', attemptsLeft: 3 }));
    await irAlCodigo();
    escribir('000000');
    confirmar();
    expect(await screen.findByRole('alert')).toHaveTextContent('El código no es correcto. Te quedan 3 intentos.');
    expect(screen.getByLabelText('Código de verificación')).toHaveValue('');
    expect(mockNavigate).not.toHaveBeenCalled();
});

test('un registro vencido regresa al formulario con el motivo', async () => {
    authService.confirmRegistration.mockRejectedValue(fallo('El código venció.', { status: 400, code: 'code_expired' }));
    await irAlCodigo();
    escribir('111111');
    confirmar();
    expect(await screen.findByRole('button', { name: 'Crear cuenta' })).toBeInTheDocument();
    expect(screen.getByText('El código venció.')).toBeInTheDocument();
    expect(sessionStorage.getItem('registroPendiente')).toBeNull();
});

test('si el correo ya tiene cuenta ofrece iniciar sesión', async () => {
    authService.confirmRegistration.mockRejectedValue(fallo('x', { status: 409 }));
    await irAlCodigo();
    escribir('111111');
    confirmar();
    expect(await screen.findByText('Ese correo ya tiene una cuenta en Avizum.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Ir a iniciar sesión' })).toHaveAttribute('href', '/Login');
});

test('reenviar espera 60 segundos y después manda un código nuevo', async () => {
    jest.useFakeTimers();
    try {
        resendRegistrationCode.mockResolvedValue({});
        await irAlCodigo();
        expect(screen.getByRole('button', { name: /Reenviar código \(/ })).toBeDisabled();
        for (let i = 0; i < 60; i += 1) act(() => { jest.advanceTimersByTime(1000); });
        fireEvent.click(screen.getByRole('button', { name: 'Reenviar código' }));
        expect(await screen.findByRole('status')).toHaveTextContent('Te enviamos un código nuevo');
        expect(resendRegistrationCode).toHaveBeenCalledWith('reg-1');
    } finally {
        jest.useRealTimers();
    }
});

test('al recargar sigue en el paso del código y se puede usar otro correo', () => {
    sessionStorage.setItem('registroPendiente', JSON.stringify({ registrationId: 'reg-9', email: 'yo@correo.com' }));
    render(<Singin />);
    expect(screen.getByLabelText('Código de verificación')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Usar otro correo' }));
    expect(screen.getByRole('button', { name: 'Crear cuenta' })).toBeInTheDocument();
    expect(sessionStorage.getItem('registroPendiente')).toBeNull();
});

test('si el correo no se pudo enviar, se queda en el formulario y lo dice', async () => {
    createUser.mockRejectedValue(fallo('No pudimos enviar el correo. Intenta de nuevo en unos minutos.', { status: 503 }));
    render(<Singin />);
    fill();
    fireEvent.click(screen.getByRole('checkbox', { name: /He leído y acepto/ }));
    submit();
    expect(await screen.findByText(/No pudimos enviar el correo/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Código de verificación')).not.toBeInTheDocument();
});

test('los botones secundarios no envían el formulario del código', async () => {
    await irAlCodigo();
    escribir('123456');
    fireEvent.click(screen.getByRole('button', { name: 'Usar otro correo' }));
    expect(authService.confirmRegistration).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Crear cuenta' })).toBeInTheDocument();
});
