function platform_build_bootimg(){
	local KERNEL="${OUTDIR}/uefi-${DEVICE}-kernel"
	if [ ! -f "${KERNEL}" ]
	then
		KERNEL="${WORKSPACE}/uefi-${DEVICE}-kernel"
	fi
	python3 "${ROOTDIR}/tools/pack_hawaii_bootimg.py" \
		--device "${DEVICE}" \
		--outdir "${OUTDIR}" \
		--kernel "${KERNEL}" \
		||return "$?"
}
