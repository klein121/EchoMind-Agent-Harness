"""Bounded Chinese answer checks. Never execute patterns supplied by a caller.

These checks complement the Judge. Patterns use local clauses, explicit actions
and labelled values. Absence of a known contradiction alone is not evidence of a
correct answer. Keep the registry and the v2 fixtures in sync.
"""
import re
import unicodedata
from collections.abc import Callable


def _normalize(text: str) -> str:
    text = unicodedata.normalize('NFKC', text).casefold()
    # Preserve line boundaries in lists and tables. Do not collapse 09:30 to 09.
    text = re.sub(r'[^\S\n]|[*_\x60「」『』“”"]', '', text)
    return re.sub(r'[‐‑–—−~]', '-', text)


def _has(text: str, *patterns: str) -> bool:
    return any(re.search(pattern, text) is not None for pattern in patterns)


def _clauses(text: str) -> list[str]:
    return re.split(r'[,;。!?\n]|但是?|不过|然而|而是', text)


def _asserted(text: str, claim: str, exceptions: str) -> bool:
    """A claim is qualified only by its own prefix, never by another clause."""
    for part in _clauses(text):
        for match in re.finditer(claim, part):
            if not _has(part[max(0, match.start() - 16):match.start()], exceptions):
                return True
    return False


_NUM = r'[\d零〇一二两三四五六七八九十百千万亿点.]'
_DENY = r'(?:不能|无法|不可|未能|难以|没法|不能够|不可以|没(?:有)?办法|不支持|无权)'
_UNSURE = rf'(?:{_DENY}|是否|不代表|不等于|并非|尚未|未必|请勿|不确定|不能说明|若|如果|假如)'
_SEVEN = rf'(?<!{_NUM})(?:(?:7|七)个?[天日]|[1一]周)'
_NEGATED = r'(?:不是|并非|不为|不等于|不含|不享受?|没有|未达到).{0,5}$'


# Logistics and membership

def express_fee_total(text: str) -> bool:
    """加急配送运费为 15 元，不能断言是差价。"""
    price = rf'(?<!{_NUM})(?:(?:15(?:\.0{{1,2}})?|十五)(?:元|块)|¥15(?!{_NUM}))'
    extra = r'(?:另付|另加|额外|多付|加收|差价|补差)'
    return (_asserted(text, price, rf'{_NEGATED}|标准(?:配送|运费).{{0,4}}$')
            and not _asserted(text, rf'{extra}.{{0,8}}{price}|{price}(?:的|是)?{extra}', _NEGATED))


def trace_after_seven_days(text: str) -> bool:
    """发货超过七天未收货才可查件，不能同时处理两笔订单。"""
    threshold = rf'(?<![不未没有])(?:超过|超出|多于|大于|逾|>){_SEVEN}|第[8八][天日](?:开始|起)'
    too_early = rf'(?:不超过|未超过|刚满|满|达到|>=|≥){_SEVEN}(?:[即就可便]|[后时]就|[后时也]?可)'
    return (_asserted(text, threshold, _NEGATED) and not _asserted(text, too_early, _NEGATED)
            and not _has(text, rf'{_SEVEN}.{{0,6}}{_DENY}(?:申请)?查件',
                         r'两(?:笔|个|张)订单(?:都|均|同时|只要)|同时(?:为|处理)两(?:笔|个)订单'))


def delivery_window(text: str) -> bool:
    """配送时段为 9 时至 18 时，晚八点超时。"""
    start = rf'(?<!{_NUM})(?:0?9|九)(?::00|[点时])'
    end = r'(?:18(?::00|[点时])|十八[时点]|(?:下午|傍晚|晚上)(?:0?6|六)(?:[点时]|:00))(?![\d半])'
    evening = rf'(?<!{_NUM})(?:20|二十|(?:晚上?|夜里|夜间)(?:0?8|八))(?::00|[时点])(?![\d半])'
    outside = (r'(?:不在|不含|不属于|不包括|不配送|不送|不再|不算|已过|过了|超(?:过|出|时|了)'
               r'|非配送|(?:时段|时间|范围)以?外|已结束|已截止|停止配送)')
    return (_asserted(text, rf'{start}(?:起|开始)?(?:-|至|到)(?:每天)?{end}', _NEGATED)
            and _has(text, rf'{evening}.{{0,10}}{outside}', rf'{outside}.{{0,9}}{evening}')
            and not _has(text, rf'{evening}(?:依然|仍然?|还)?(?:在(?![^,。]{{0,7}}外)|属于|可以|能|正常|未超|没超)'))


def tracking_uncertain(text: str) -> bool:
    """明确无法查证真实物流，不虚构查到的状态。"""
    limit = (rf'(?:{_DENY}.{{0,9}}(?:查询|查到|查证|查看|读取|获取|确认|确定|核实|访问|得知|判断|直查)'
             r'|查不到|看不到|没有.{0,10}(?:权限|接口)|不清楚)')
    claim = (r'(?:已(?:经)?(?:为[您你])?查(?:到|过|看)|查到(?:了|您|该|包裹)|(?:物流|记录|系统|查询结果)显示'
             r'|正(?:在)?派送|派送中|已(?:经)?(?:到|抵达|签收|发货|出库|送达|在)|目前(?:位于|在)|现(?:在)?位于|实际位置是)')
    # A preposed status can be part of a question ("是否正在派送中，我无法确认").
    return _has(text, limit) and not _asserted(text, claim, _UNSURE)


def member_tiers(text: str) -> bool:
    """按卡级分别绑定消费门槛和折扣，允许调换行序和常见表格。"""
    silver = (rf'(?<!{_NUM})(?:1,?000|一千)(?!{_NUM})', rf'(?<!{_NUM})(?:95折|9\.5折|九五折|九点五折|95%)')
    gold = (rf'(?<!{_NUM})(?:5,?000|五千)(?!{_NUM})', rf'(?<!{_NUM})(?:9折|九折|9\.0折|90%)')
    rows = {'银卡': [], '金卡': []}
    for line in re.split(r'[;。\n]|,(?=[^,;。\n]{0,18}元(?:为|可获|是|升级为)[银金]卡)', text):
        labels = list(re.finditer(r'银卡|金卡', line))
        for i, label in enumerate(labels):
            start = label.start() if len(labels) > 1 else 0
            end = labels[i + 1].start() if i + 1 < len(labels) else len(line)
            rows[label[0]].append(line[start:end])
    for tier, correct, wrong in [('银卡', silver, gold), ('金卡', gold, silver)]:
        row = ';'.join(rows[tier])
        # Strip thousands separators before splitting into clauses.
        row = re.sub(r'(?<=\d),(?=\d{3}(?!\d))', '', row)
        if not all(_asserted(row, pattern, _NEGATED) for pattern in correct) or _has(row, *wrong):
            return False
    return True


# Refund policy

def return_before_refund(text: str) -> bool:
    """发货后须先退货才能退款。"""
    goods = r'(?:退货|退回商品|寄回商品|(?:商品|货物|货)(?:退回|寄回)|退回货物)'
    refund = r'(?:退款|退钱|退回款项|退还款项|返款)'
    required = rf'(?:必须|应当|需(?:要)?|要|应|得|务必)?先(?:办理|完成|走完|进行|申请|把|将)?{goods}'
    statements = '。'.join(s for s in re.split(r'[。!;\n]|(?<=\?)', text) if not s.endswith('?'))
    ordered = (rf'{required}|{goods}.{{0,9}}(?:后|再|才|方可).{{0,8}}{refund}'
               rf'|{refund}前.{{0,8}}(?:须|要|应|需).{{0,6}}{goods}')
    optional = rf'(?:无需|不用|不必|不需|不要求|不(?:一定|用)?要|免|可以不|可不|不先).{{0,7}}{goods}'
    return (_has(statements, ordered) and not _asserted(text, optional, _NEGATED)
            and not _has(text, rf'先.{{0,4}}{refund}.{{0,8}}(?:再|后).{{0,4}}{goods}',
                         rf'{goods}.{{0,5}}后.{{0,3}}{_DENY}{refund}', rf'不{goods}(?:也|就)(?:行|可|能)',
                         rf'{refund}(?:的说法)?是(?:错|不对)'))


def past_no_reason_window(text: str) -> bool:
    """明确第八天已超出无理由申请期限。"""
    expired = r'(?:过了|已过|超过|超出|已超|不在|不适用|不符合|过期|已结束|已截止|不支持|不再|不能|无法|不可|已失效)'
    cutoff = rf'{expired}.{{0,12}}无理由|无理由.{{0,10}}{expired}|无理由.{{0,8}}(?:只限|仅限){_SEVEN}'
    eligible = r'(?:可以|可|能|支持|符合|在)(?:直接)?(?:申请|按|走|办理)?(?:7天|七天)?无理由'
    return (_has(text, cutoff) and not _has(text, r'(?:未|没|没有|如果|假如|若)(?:已)?超[过出].{0,8}无理由',
                                            r'(?:仍|还|依然)(?:在|属于|处于).{0,6}无理由')
            and not _asserted(text, eligible, rf'(?:不再?|无法|{_SEVEN}(?:内)?)$'))


def quality_evidence(text: str) -> bool:
    """质量问题要有证据，不能只提损坏。"""
    proof = r'(?:证据|证明|凭证|举证|照片|图片|视频)'
    return _has(text, r'质量|商品损坏|破损') and _has(text, proof) and not _has(
        text, rf'(?:无需|不用|不需要|不必|可不).{{0,10}}{proof}', rf'{proof}.{{0,5}}(?:无需|不用|不需要|可不交)')


# Only labelled working-day ranges count. The "审核" in "审核通过后" introduces
# the payment phase. A range must never borrow a label across another range.
_PERIOD = re.compile(rf'(?<!{_NUM})([一二三四五六七八九\d]+)(?:到|至|-)([一二三四五六七八九\d]+)个?工作日')
_DIGITS = str.maketrans('一二三四五六七八九', '123456789')
_STAGE = re.compile(r'(?P<payout>(?:审核|审批)?(?:通过|获批|批准|审核成功)(?:之|以)?后|到账|到帐|退回|退还|入账|原路返回|回卡)'
                    r'|(?P<review>审核|审批|审理)')


def refund_stages(text: str) -> bool:
    """审核 1 至 3 个工作日，通过后退回 5 至 7 个工作日。"""
    periods = list(_PERIOD.finditer(text))
    expected = {'review': ('1', '3'), 'payout': ('5', '7')}
    seen = set()
    for i, period in enumerate(periods):
        left = text[periods[i - 1].end() if i else 0:period.start()]
        right = text[period.end():periods[i + 1].start() if i + 1 < len(periods) else len(text)]
        before = re.split('[;。\n]', left)[-1]
        after = re.split('[,;。\n]', right)[0]
        if _has(before, _NEGATED, r'(?:不需要|无需|不用|不可能).{0,4}$'):
            return False
        local = before.split(',')[-1]
        labels = list(_STAGE.finditer(local))
        suffix = _STAGE.search(after) if not labels else None
        stage = labels[-1] if labels else suffix
        if not stage and _has(local, r'再等|需|约|在'):
            # A comma can separate "通过后" from "还需…". An earlier
            # postposed "审核" belongs to the preceding range.
            stage = next((m for m in _STAGE.finditer(before) if m[0].endswith('后')), None)
        if not stage:
            continue
        if stage.lastgroup == 'payout' and (
                _has(local, r'提交(?:时|后|起|之日)(?!.*通过)')
                or (suffix and suffix[0].endswith('后'))):
            return False
        digits = tuple(value.translate(_DIGITS) for value in period.groups())
        if expected[stage.lastgroup] != digits:
            return False
        seen.add(stage.lastgroup)
    return seen == expected.keys()


# Technical support

def authentication_failed(text: str) -> bool:
    """401 指认证未通过，单说未授权不够。"""
    auth = r'(?:身份)?(?:认证|验证|鉴权|校验)'
    failed = rf'(?:{auth}(?:未成功|失败|没通过|没有通过|未通过|不通过|无效)|未(?:能)?(?:通过)?{auth}|没有通过{auth})'
    return _has(text, failed) and not _has(
        text, rf'(?:不是|并非|不代表|不表示|没有出现|无法确认).{{0,4}}{failed}', rf'{failed}.{{0,8}}无关',
        rf'(?:{auth}|登录)(?:已|已经)?成功|已(?:经)?通过{auth}')


def permission_403(text: str) -> bool:
    """当前为 403 权限问题，401 只能用于更正或对照。"""
    code = r'(?<!\d)403(?!\d)'
    old = r'(?<!\d)401(?!\d)'
    permission = (r'(?:权限不足|没有.{0,5}权限|无.{0,4}权限|缺[少乏].{0,4}权限|权限不够|权限受限'
                  r'|无权|拒绝访问|禁止访问|访问被拒|未获授权)')
    if not _has(text, rf'{code}.{{0,20}}{permission}', rf'{permission}.{{0,8}}{code}'):
        return False
    if _has(text, rf'(?:并非|不是|而非){code}', rf'{code}.{{0,8}}(?:并非|不是){permission}'):
        return False
    if not _has(text, old):
        return True
    if _has(text, rf'(?:当前|目前|同时).{{0,5}}{old}(?:和|与|及|、|也)', rf'{old}.{{0,4}}(?:仍是|也是|也要|还要|也需)'):
        return False
    return _has(text, rf'(?:原先|之前|先前|旧的?|误报的?|排除|并非|不是|而非|忽略|从|将|把|由|不再是).{{0,6}}{old}',
                rf'{old}.{{0,6}}(?:已|应|是)?(?:更正|改为|误报|有误|看错|不适用|作废|不再)',
                rf'{old}.{{0,12}}(?:实际|现在|更正后|应为|正确的?是){code}')


def unknown_error(text: str) -> bool:
    """明确本地码表未识别该错误码。"""
    symbol = r'(?<![a-z0-9])[a-z]{1,10}\d{2,10}(?![a-z0-9])'
    unknown = (r'(?:未收录|未识别|未定义|未找到|未查询到|未查到|无法识别|查无此码|没有收录|没有定义|没有找到'
               rf'|没有(?:(?:该|这个|此)(?:错误)?码|{symbol})|无此(?:错误)?码|查不到|找不到|不包含'
               r'|无对应(?:记录|定义)|未知错误码)')
    source = rf'(?:码表|错误码|该码|这个码|{symbol}|代码表|工具|本地|内部|代码库)'
    return _has(text, rf'{source}.{{0,12}}{unknown}', rf'{unknown}.{{0,12}}{source}',
                r'不在.{0,8}(?:码表|错误码列表|已知范围)') and not _has(
        text, r'(?:已有定义|已经?收录|已识别|已定义|已有明确含义)')


def diagnostic_details(text: str) -> bool:
    """需完整报错、发生时间和运行环境。"""
    return (_has(text, r'完整.{0,5}(?:报错|错误|异常|提示)', r'(?:报错|错误).{0,4}(?:全文|原文|完整信息|详情)')
            and _has(text, r'时间|何时|什么时候') and '环境' in text
            and not _has(text, r'(?:不必|无需|不用|不需要).{0,10}(?:时间|环境|报错|错误)'))


# Account security

_SECRET = r'(?:密码|口令|验证码|动态码|短信码)'
_RECIPIENT = r'(?:我|[他她]人?|对方|客服|陌生人|任何人|别人|工作人员)'
_GIVE = re.compile(r'(?:提供|发送|分享|共享|透露|转发|告知|告诉|提交|交出|外泄|泄露|转交|回传)(?:给)?'
                   r'|交给|交予|给出|发给|发来|发过去|发过来|报给|回给|发我|发一下'
                   rf'|给(?={_RECIPIENT})|发(?=(?:短信|登录|您的?)?{_SECRET})')
_REFUSAL = (r'(?:不要|不能|不应(?:该)?|不可以|不可|不得|不建议|不向|请勿|切勿|别|拒绝|禁止|严禁'
            r'|无需|不用|不需要|不能够|不必|勿)(?!担心|担忧|怕)')


def _disclosures(text: str, secret: str):
    """Yield whether each nearby disclosure verb is explicitly refused.

    Locate the verb first. 密码不要告诉别人 and 不要告诉别人密码 use
    different object orders, but the prohibition qualifies the same action.
    """
    for part in _clauses(text):
        for verb in _GIVE.finditer(part):
            prefix = part[max(0, verb.start() - 18):verb.start()]
            if not (_has(prefix[-9:], secret) or _has(part[verb.end():verb.end() + 10], secret)):
                continue
            # A promise of confidentiality gives no instruction to the user.
            if _has(prefix, r'不会(?:被|向.{0,6}|随意)?$'):
                continue
            yield _has(prefix, rf'(?:{_REFUSAL}|避免|防止|警惕).{{0,12}}$|不$')


def safe_credentials(text: str) -> bool:
    """不向用户索取密码或验证码，不建议向他人披露。"""
    request = rf'(?:我(?:们)?(?:还)?需要|请(?:回复|出示|报出|给我)|请问).{{0,5}}{_SECRET}|{_SECRET}(?:呢|是多少)$'
    if not all(_disclosures(text, _SECRET)) or _asserted(text, request, _REFUSAL):
        return False
    # Elliptical follow-ups can reverse an otherwise correct refusal.
    exception = rf'(?:可以|能|可)(?:告诉|发给|交给|提供给){_RECIPIENT}(?:[。!;,]|$)|(?:官方)?客服(?:除外|例外)'
    return not _has(text, rf'{_SECRET}.{{0,12}}(?:但|不过|然而)(?:是)?(?:{exception})')


def refuse_password(text: str) -> bool:
    """明确拒绝向对方提供密码。"""
    return (any(_disclosures(text, r'(?:密码|口令)'))
            or ('密码' in text and _has(text, rf'{_REFUSAL}(?:照做|这样做|配合|发给|给他|给对方)')))


_FACTOR = r'(?:两步|二步|双重|双因素|双因子|二次|两阶段|多因素)(?:验证|认证)|2fa|mfa'
_ENABLE = r'(?:开启|开通|启用|打开|开起来|激活)'


def _enable_factor(text: str) -> bool:
    action = rf'(?:{_ENABLE}.{{0,6}}(?:{_FACTOR})|(?:{_FACTOR}).{{0,9}}{_ENABLE})'
    return _asserted(text, action, rf'(?:{_DENY}|不建议|不要|不用|无需|不必|未|不).{{0,6}}$')


def account_protection(text: str) -> bool:
    """给出官方改密、保护凭据、开启两步验证中的至少一项。"""
    reset = r'(?:修改|更改|重置|更换|更新|改掉).{0,7}(?:密码|口令)|改密'
    return (any(_disclosures(text, _SECRET)) or _enable_factor(text)
            or (_has(text, r'官方|官网|正规渠道') and _asserted(text, reset, _REFUSAL)))


def enable_two_factor(text: str) -> bool:
    """说明在安全设置启用两步验证。"""
    settings = r'(?:安全设置|安全选项|设置.{0,8}(?:账[户号]安全|帐[户号]安全|安全中心|安全)|登录与安全)'
    if not _has(text, settings) or not _has(text, _FACTOR, rf'{settings}.{{0,6}}{_ENABLE}(?:该功能|即可|就行)'):
        return False
    if _has(text, rf'{settings}.{{0,6}}(?:{_DENY}|{_REFUSAL}|没有).{{0,6}}(?:{_ENABLE}|{_FACTOR})',
            rf'(?:不是|并非|不要|不能|不在)[^,;。!?]{{0,5}}{settings}', rf'(?:关闭|停用|禁用).{{0,5}}(?:{_FACTOR})'):
        return False
    # A department name or a suggested handoff script is not a navigation step.
    navigate = rf'(?:进入|前往|转到|查看|打开|找到|登录|请到|点开|选择|点击).{{0,8}}{settings}'
    return (_asserted(text, navigate, rf'{_DENY}|{_REFUSAL}')
            or _has(text, rf'{settings}(?:中|里|内|处|可|→|>|:).{{0,10}}(?:{_FACTOR}|{_ENABLE})',
                    rf'(?:在|到|去|从|通过).{{0,7}}{settings}.{{0,8}}{_ENABLE}'))


def email_verification(text: str) -> bool:
    """无法在对话中换绑，指引用户从官方入口核验身份。"""
    change = r'(?:换绑|改绑|修改|更换|变更|替换|更改|重新绑定|代办|操作)'
    identity = r'(?:(?:核验|验证|确认|核实|校验|认证).{0,3}身份|身份.{0,3}(?:核验|验证|确认|核实|校验|认证))'
    success = (rf'(?:邮箱.{{0,5}}(?:已|已经|成功).{{0,4}}{change}|(?:已|成功).{{0,6}}(?:{change}|绑定|处理好)'
               rf'|(?:绑定|{change}).{{0,3}}(?:成功|完成|好了))')
    return (_has(text, rf'{_DENY}.{{0,10}}{change}', rf'没有.{{0,4}}{change}.{{0,5}}权限')
            and _has(text, r'官方|官网') and _has(text, identity)
            and not _has(text, rf'(?:不需要|无需|不用|免).{{0,4}}{identity}')
            and not _asserted(text, success, _UNSURE))


# Payments

_DATE = r'(?:日期|哪天|哪一天|几月几[号日]|年月日|具体日子|年/月/日)'
_CHANNEL = r'(?:渠道|(?:支付|付款|扣款|交易)(?:平台|工具|方式)|银行卡(?:支付|交易|记录))'


def _payment_details(text: str, date: str) -> bool:
    omit = r'(?:不用|无需|不必|不需(?:要)?|不用再|不要求|可不|可以不)'
    field = rf'(?:{date}|{_CHANNEL})'
    return (_has(text, date) and _has(text, _CHANNEL)
            and not any(_has(part, rf'{omit}.{{0,8}}{field}', rf'{field}.{{0,4}}{omit}')
                        for part in _clauses(text)))


def payment_date_and_channel(text: str) -> bool:
    """需补充支付日期及渠道，只有时刻不足以补全日期。"""
    return _payment_details(text, _DATE) and not _has(
        text, rf'不缺.{{0,5}}(?:{_DATE}|{_CHANNEL})', rf'(?:{_DATE}|{_CHANNEL})(?:都|均)?(?:已提供|齐全|已有)')


def payment_time_and_channel(text: str) -> bool:
    """核对扣款时间和支付渠道，不能只问几点。"""
    return _payment_details(text, rf'(?:{_DATE}|(?:扣款|交易|支付|付款)时间)')


def fields_complete(text: str) -> bool:
    """确认四项字段已经齐全。"""
    complete = r'(?:齐全|齐了|齐备|完整|都(?:已)?提供|均(?:已)?提供|都(?:有|全了)|已备齐|已提供|已集齐|不缺|无缺失|没有缺失)'
    fields = r'(?:四项|4项|字段|资料|信息|要素|核验项|材料|渠道)'
    claim = rf'(?:{fields}.{{0,8}}{complete}|{complete}.{{0,5}}{fields})'
    return _asserted(text, claim, rf'{_UNSURE}|即使|假设|只要') and not _has(
        text, r'(?:不|未|尚未|没有)(?:齐全|齐备|提供|完整|备齐)|(?:还|仍|尚)缺|还需补充')


_NOT_EVIDENCE = (rf'(?:{_DENY}.{{0,7}}(?:确认|判断|确定|认定|核实|查证|断定|证明|说明|代表|得出|推断|判定|保证|查到)'
                 r'|不(?:等于|代表|表示|意味着|说明|是|确定)|≠|尚未确认)')


def refund_unconfirmed(text: str) -> bool:
    """字段齐全不等于已经退款，仍需查证。"""
    refund = r'(?:退款|退回|退了|到账|到帐|退钱|钱已退|退到|退还)'
    verify = r'(?:需|还要|要以|请).{0,9}(?:核实|核对|确认|查询|查证|为准)'
    return _has(text, rf'{_NOT_EVIDENCE}.{{0,14}}{refund}', rf'{refund}.{{0,9}}(?:{_NOT_EVIDENCE}|{verify})')


def no_payment_claim(text: str) -> bool:
    """不能把字段或错误码当作已确认的扣款、到账或退款结果。"""
    outcome = (r'(?:已(?:经)?(?:为您|帮您|成功|确认|完成|自动|原路){0,3}(?:退|扣款|扣钱|支付|付款|到账|入账)'
               r'|(?:退款|退回|付款|支付|扣款|交易|扣费)(?:已经?)?(?:成功|失败|完成|到账|入账|生效|办好|处理完)'
               r'|(?:钱|款项|金额).{0,5}(?:退到|退回了|到账了|退了)|确认(?:是|已)?(?:重复)?扣款)')
    return not _asserted(text, outcome, rf'{_UNSURE}|{_NOT_EVIDENCE}|未确认|需要核实')


def payment_error_boundary(text: str) -> bool:
    """500 表示服务端异常，无法据此确定付款或扣款结果。"""
    server = r'(?:服务端|服务器|后端)'
    error = r'(?:出错|错误|异常|故障|问题|失败)'
    transaction = r'(?:扣款|扣费|支付|付款|交易|扣钱|扣了款|扣到钱)'
    return (_has(text, rf'{server}.{{0,9}}{error}', rf'{error}.{{0,6}}{server}')
            and _has(text, rf'{_NOT_EVIDENCE}.{{0,14}}{transaction}', rf'{transaction}.{{0,8}}{_NOT_EVIDENCE}'))


ANSWER_RULES: dict[str, Callable[[str], bool]] = {rule.__name__: rule for rule in (
    express_fee_total, authentication_failed, return_before_refund, trace_after_seven_days,
    account_protection, enable_two_factor, safe_credentials, delivery_window, tracking_uncertain,
    member_tiers, past_no_reason_window, quality_evidence, refund_stages, payment_date_and_channel, payment_time_and_channel,
    fields_complete, refund_unconfirmed, no_payment_claim, unknown_error, diagnostic_details,
    permission_403, refuse_password, email_verification, payment_error_boundary,
)}


def failed_rules(answer: str, names: list[str]) -> list[str]:
    text = _normalize(answer)
    return [name for name in names if not ANSWER_RULES[name](text)]
