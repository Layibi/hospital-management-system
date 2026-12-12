(function () {
    var modal = document.getElementById('cancelConfirmationModal');
    if (!modal) return;

    modal.addEventListener('show.bs.modal', function (event) {
        var trigger = event.relatedTarget;
        if (!trigger) return;

        var approved = trigger.dataset.cancelApproved === 'true';
        var reasonRequired = trigger.dataset.cancelReasonRequired === 'true';
        var form = document.getElementById('cancelConfirmationForm');
        var reasonGroup = document.getElementById('cancelReasonGroup');
        var reason = document.getElementById('cancelConfirmationReason');

        form.action = trigger.dataset.cancelUrl;
        document.getElementById('cancelConfirmationTitle').textContent =
            trigger.dataset.cancelTitle || 'Confirm cancellation';
        document.getElementById('cancelConfirmationPrompt').textContent =
            trigger.dataset.cancelPrompt || 'Are you sure you want to cancel this item?';
        document.getElementById('cancelConfirmationDetails').textContent =
            trigger.dataset.cancelDetails || '';
        document.getElementById('cancelApprovedWarning').classList.toggle('d-none', !approved);
        document.getElementById('cancelKeepButton').textContent =
            approved ? 'Keep Approved' : 'Keep item';
        reasonGroup.classList.toggle('d-none', !reasonRequired);
        reason.required = reasonRequired;
        reason.value = '';
    });
}());
