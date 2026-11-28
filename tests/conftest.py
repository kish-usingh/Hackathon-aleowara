from pathlib import Path

import pytest

PACK = Path(__file__).resolve().parents[1] / "INNOVEDAM_2026_Participant_Pack"
WORKBOOKS = {
    "client_delivery": PACK / "PS03_1_Client_Delivery.xlsx",
    "procure_to_pay": PACK / "PS03_2_Procure_to_Pay.xlsx",
    "it_incident": PACK / "PS03_3_IT_Incident.xlsx",
    "employee_onboarding": PACK / "PS03_4_Employee_Onboarding.xlsx",
}


@pytest.fixture(params=sorted(WORKBOOKS))
def workbook(request):
    return WORKBOOKS[request.param]


@pytest.fixture
def client_delivery():
    return WORKBOOKS["client_delivery"]
