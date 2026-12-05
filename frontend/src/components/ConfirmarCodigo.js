import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Input from "./ui/Input";
import Button from "./ui/Button";
import { ErrorBox, StatusBox, linkClass } from "./AuthCard";
import authService from "../services/authService";
import { resendRegistrationCode } from "../services/emailAccountService";

const ESPERA_REENVIO = 60;

// Segundo paso del registro: la cuenta se crea solo cuando el código del correo es correcto.
// onConfirmed(): la sesión ya quedó guardada. onRestart(mensaje): hay que volver al formulario.
const ConfirmarCodigo = ({ registrationId, email, onConfirmed, onRestart }) => {
    const [code, setCode] = useState("");
    const [error, setError] = useState("");
    const [aviso, setAviso] = useState("");
    const [enviando, setEnviando] = useState(false);
    const [reenviando, setReenviando] = useState(false);
    const [yaExiste, setYaExiste] = useState(false);
    const [espera, setEspera] = useState(ESPERA_REENVIO);

    useEffect(() => {
        if (espera <= 0) return undefined;
        const timer = setTimeout(() => setEspera((s) => s - 1), 1000);
        return () => clearTimeout(timer);
    }, [espera]);

    const confirmar = async (e) => {
        e.preventDefault();
        if (code.length !== 6 || enviando) return;
        setEnviando(true);
        setError("");
        setAviso("");
        try {
            await authService.confirmRegistration(registrationId, code);
            onConfirmed();
        } catch (err) {
            setEnviando(false);
            if (err.code === "code_expired") {
                onRestart(err.message);
            } else if (err.status === 409) {
                setYaExiste(true);
            } else {
                const quedan = err.attemptsLeft;
                setError(
                    quedan === 0 ? "Se agotaron los intentos. Pide un código nuevo."
                        : quedan > 0 ? `${err.message} Te quedan ${quedan} ${quedan === 1 ? "intento" : "intentos"}.`
                            : err.message
                );
                setCode("");
            }
        }
    };

    const reenviar = async () => {
        setReenviando(true);
        setError("");
        setAviso("");
        try {
            await resendRegistrationCode(registrationId);
            setAviso("Te enviamos un código nuevo. El anterior ya no sirve.");
            setCode("");
            setEspera(ESPERA_REENVIO);
        } catch (err) {
            if (err.code === "code_expired") {
                onRestart(err.message);
                return;
            }
            setError(err.message);
        } finally {
            setReenviando(false);
        }
    };

    if (yaExiste) {
        return (
            <div role="alert" className="tw-text-sm tw-text-ink">
                <p className="tw-mt-0 tw-mb-4">Ese correo ya tiene una cuenta en Avizum.</p>
                <Link to="/Login" className={linkClass}>Ir a iniciar sesión</Link>
            </div>
        );
    }

    return (
        <form onSubmit={confirmar}>
            <p className="tw-text-sm tw-text-ink tw-mt-0 tw-mb-4">
                Enviamos un código de 6 dígitos a <strong>{email}</strong>. Escríbelo para crear tu cuenta. Vence en 15
                minutos; si no lo ves, revisa tu carpeta de spam.
            </p>
            {error && <ErrorBox>{error}</ErrorBox>}
            {aviso && <StatusBox>{aviso}</StatusBox>}
            <Input
                label="Código de verificación"
                id="code"
                mono
                inputMode="numeric"
                autoComplete="one-time-code"
                autoFocus
                value={code}
                // también limpia lo pegado, p. ej. "123 456"
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                className="tw-mb-4"
            />
            <Button type="submit" variant="dark" size="lg" disabled={code.length !== 6 || enviando} className="tw-w-full">
                {enviando ? "Confirmando..." : "Confirmar y crear cuenta"}
            </Button>
            <div className="tw-flex tw-flex-wrap tw-justify-between tw-gap-2 tw-mt-4">
                <Button type="button" variant="outline" size="sm" onClick={reenviar} disabled={espera > 0 || reenviando}>
                    {reenviando ? "Enviando..." : espera > 0 ? `Reenviar código (${espera} s)` : "Reenviar código"}
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={() => onRestart("")}>
                    Usar otro correo
                </Button>
            </div>
        </form>
    );
};

export default ConfirmarCodigo;
