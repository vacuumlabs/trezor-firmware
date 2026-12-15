# This file is part of the Trezor project.
#
# Copyright (C) SatoshiLabs and contributors
#
# This library is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License version 3
# as published by the Free Software Foundation.
#
# This library is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the License along with this library.
# If not, see <https://www.gnu.org/licenses/lgpl-3.0.html>.

import pytest

from trezorlib import cardano, messages

BLS_KEY = {"public_key": "aa" * 192, "possession_proof": "bb" * 96}


def _pool_certificate(**extra):
    pool_parameters = {
        "pool_id": "cc" * 28,
        "vrf_key_hash": "dd" * 32,
        "pledge": "500000000",
        "cost": "340000000",
        "margin": {"numerator": "1", "denominator": "50"},
        "reward_account": "stake1uyehkck0lajq8gr28t9uxnuvgcqrc6070x3k9r8048z8y5gh6ffgw",
        "owners": [],
        "relays": [],
    }
    pool_parameters.update(extra)
    return {
        "type": messages.CardanoCertificateType.STAKE_POOL_REGISTRATION,
        "pool_parameters": pool_parameters,
    }


def _parse_pool_parameters(**extra):
    certificate, _ = cardano.parse_certificate(_pool_certificate(**extra))
    assert certificate.pool_parameters is not None
    return certificate.pool_parameters


def test_bls_key_missing_is_absent():
    params = _parse_pool_parameters()
    assert params.bls_key_presence == messages.CardanoPoolBlsKeyPresence.ABSENT
    assert params.bls_public_key is None
    assert params.bls_possession_proof is None


def test_bls_key_null():
    params = _parse_pool_parameters(bls_key=None)
    assert params.bls_key_presence == messages.CardanoPoolBlsKeyPresence.NULL
    assert params.bls_public_key is None
    assert params.bls_possession_proof is None


def test_bls_key_present():
    params = _parse_pool_parameters(bls_key=BLS_KEY)
    assert params.bls_key_presence == messages.CardanoPoolBlsKeyPresence.PRESENT
    assert params.bls_public_key == bytes.fromhex(BLS_KEY["public_key"])
    assert params.bls_possession_proof == bytes.fromhex(BLS_KEY["possession_proof"])


@pytest.mark.parametrize(
    "bls_key",
    [
        {"public_key": BLS_KEY["public_key"]},
        {"possession_proof": BLS_KEY["possession_proof"]},
        {},
        "aa" * 192,
        [],
    ],
    ids=["no_proof", "no_key", "empty_object", "string", "list"],
)
def test_bls_key_invalid_shape(bls_key):
    with pytest.raises(ValueError, match="bls_key"):
        cardano.parse_certificate(_pool_certificate(bls_key=bls_key))


class FakeSession:
    def __init__(self, version):
        self.version = version

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def call(self, *args, **kwargs):
        raise AssertionError("the device must not be called")


def _sign_tx(session, bls_key_presence, **pool_kwargs):
    certificate = messages.CardanoTxCertificate(
        type=messages.CardanoCertificateType.STAKE_POOL_REGISTRATION,
        pool_parameters=messages.CardanoPoolParametersType(
            pool_id=b"\xcc" * 28,
            vrf_key_hash=b"\xdd" * 32,
            pledge=1,
            cost=1,
            margin_numerator=1,
            margin_denominator=2,
            reward_account="stake1uyehkck0lajq8gr28t9uxnuvgcqrc6070x3k9r8048z8y5gh6ffgw",
            owners_count=0,
            relays_count=0,
            bls_key_presence=bls_key_presence,
            **pool_kwargs,
        ),
    )
    return cardano.sign_tx(
        session,  # type: ignore [Argument of type "FakeSession"]
        messages.CardanoTxSigningMode.POOL_REGISTRATION_AS_OWNER,
        inputs=[],
        outputs=[],
        fee=0,
        ttl=None,
        validity_interval_start=None,
        certificates=[(certificate, ([], []))],
    )


@pytest.mark.parametrize(
    "presence",
    [
        messages.CardanoPoolBlsKeyPresence.NULL,
        messages.CardanoPoolBlsKeyPresence.PRESENT,
    ],
)
def test_sign_tx_old_firmware_rejects_bls_key(presence):
    min_version = ".".join(str(x) for x in cardano.CARDANO_POOL_BLS_KEY_MIN_VERSION)
    old = (cardano.CARDANO_POOL_BLS_KEY_MIN_VERSION[0], 0, 0)
    with pytest.raises(
        ValueError,
        match=f"Cardano pool BLS key requires firmware {min_version} or newer",
    ):
        _sign_tx(FakeSession(old), presence)


def test_sign_tx_old_firmware_allows_absent_bls_key():
    # ABSENT passes the version guard and reaches the device call
    with pytest.raises(AssertionError, match="must not be called"):
        _sign_tx(FakeSession((2, 0, 0)), messages.CardanoPoolBlsKeyPresence.ABSENT)


def test_sign_tx_new_firmware_allows_present_bls_key():
    # PRESENT passes the version guard on new firmware and reaches the device call
    with pytest.raises(AssertionError, match="must not be called"):
        _sign_tx(
            FakeSession(cardano.CARDANO_POOL_BLS_KEY_MIN_VERSION),
            messages.CardanoPoolBlsKeyPresence.PRESENT,
            bls_public_key=b"\x01" * 192,
            bls_possession_proof=b"\x02" * 96,
        )


def test_sign_tx_old_firmware_rejects_absent_with_key_set():
    min_version = ".".join(str(x) for x in cardano.CARDANO_POOL_BLS_KEY_MIN_VERSION)
    old = (cardano.CARDANO_POOL_BLS_KEY_MIN_VERSION[0], 0, 0)
    with pytest.raises(
        ValueError,
        match=f"Cardano pool BLS key requires firmware {min_version} or newer",
    ):
        _sign_tx(
            FakeSession(old),
            messages.CardanoPoolBlsKeyPresence.ABSENT,
            bls_public_key=b"\x01" * 192,
        )
