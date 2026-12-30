# The Microsoft Store page

What to enter in Partner Center for a submission. Fields not named here stay as they are. The pictures aren't in the repository, because of their size: PNG, 2080×1440, seven for each language.

## Before the first submission

1. Open the free account: <https://storedeveloper.microsoft.com>, *Individual developer*, with a personal Microsoft account. It asks for an identity document and a selfie.
2. In Partner Center: *Apps and games*, *New product*, *MSIX or PWA app*. Reserve the name **Yeddin**.
3. The values under *Product management*, *Product identity* are in [identity.json](identity.json). None of them is secret.
4. Push. The run under *Actions*, *Checks* then has a file **Microsoft-Store** at the bottom. Unpack it; the `.msix` inside is what the Store takes. It is unsigned, because the Store signs it.

## An update

*Product release*, *Start update* makes a new submission with everything from the last one. Change the package, then what differs from this page. The package comes from the release's own run under *Actions*, never from *Checks*.

## Pricing and availability

- Markets: all. Price: free. No trial.
- Discoverability, the first time: *available but not discoverable*, *direct link only*. Install it from that link and try it with a real webcam. From the next submission on: *available and discoverable*.

## Properties

- Category: Utilities & tools
- Does it access, collect or transmit personal information? **Yes** (it uses the camera). Privacy policy: `https://github.com/DalyChouikh/yeddin/blob/main/docs/PRIVACY.md`
- Website: `https://github.com/DalyChouikh/yeddin`
- Support: `https://github.com/DalyChouikh/yeddin/issues`
- Product declarations: untick what isn't so. It depends on no drivers or services by others, and it hasn't been tested against the accessibility guidelines.
- System requirements: Webcam, minimum. Memory, 4 GB minimum.

## Age ratings

Kind of app: utility. Every question about violence, sex, drugs, gambling, bought items, contact with others and shared location: **no**.

## Submission options

Why it needs `runFullTrust`:

> Yeddin is a desktop (Win32) app that moves the mouse pointer, clicks, scrolls, types with its own on-screen keyboard and presses media and page keys in other apps, following the user's hand in front of the webcam. It uses SendInput, RegisterHotKey and UI Automation (to see that a text field was clicked) for this, which need a full-trust process. It doesn't run as administrator, installs no driver or service, and changes no system settings except the volume, on the user's gesture.

Notes for certification (the one connection is true of this package only: the one from GitHub also looks for new versions):

> A webcam is required. No account is needed, and there is nothing to buy.
> 1. Start Yeddin and press Start. Allow the camera if Windows asks. The first time, a short practice opens in the window; the X at its top right ends it.
> 2. Sit about 60 cm from the webcam with light on your hand. Hold up an open hand, fingers spread, for about a second. A green light appears along the edge of the screen: Yeddin is awake.
> 3. Point with your index finger and move your whole hand: the pointer follows. Pinch thumb and index finger to click.
> 4. Hold a closed fist still for about a second: the sound is muted, or comes back. Keep an open hand up for about three seconds, and Yeddin goes to sleep. Ctrl+Alt+G switches control off and on at any time.
> 5. In mouse mode, pinch while pointing at a text field: a keyboard appears, and pinching its keys types. It can also be shown from the menu of Yeddin's icon beside the clock. Its microphone key types what is said; the first time, it asks before it downloads the speech model (31 to 33 MB for each language).
> 6. Closing the window hides Yeddin beside the clock. Right-click its icon there and choose Quit to end it. Settings, Close button, Quit makes the window's close button end it.
> The app makes one network connection, and only if the user asks for voice typing and presses Download: to huggingface.co, for the speech model. It is data, checked against its SHA-256 before use, in a folder of the app's own data. The app starts no other programs. Settings, Send feedback, opens a page on GitHub in the default browser. The certification kit's optional test "Blocked executables" names Python's and Qt's standard libraries, which could start one, and chance letters in the model files.

## Languages

The package says that Yeddin speaks English, French and Arabic, so Partner Center asks for a listing in each. If French or Arabic isn't there, add it under *Store listings*, *Manage additional languages*. Each has its own pictures; the two logos are the same in all three.

## Store listing, English (United States)

**Short description**

> Control your computer with your hand. Point to move the cursor, pinch to click, flick to turn a slide or change the song. All it needs is a webcam, and nothing leaves your computer.

**Description**

> Control your computer with your hand. All it needs is a webcam. Yeddin (يدين) is Tunisian for hands.
>
> One cold evening I wanted to use my computer without taking my hands out from under the blanket. In VR you move your hand and the cursor follows. Yeddin does that with the webcam you already have.
>
> WHAT YOUR HAND CAN DO
> Point: the cursor follows.
> Pinch with the index finger: click. Twice for a double click, hold on to drag.
> Tap the middle finger with your thumb: right click.
> V sign, up or down: scroll.
> Pinch with both hands and pull them apart: zoom in. Together: zoom out.
> Click into a text field: a keyboard appears, in English, French or Arabic. Pinch its keys to type.
> Or pinch its microphone, lower your hand and speak: Yeddin writes it, without the "um"s.
> Thumb up or down: volume.
> Open hand, held: change to swipe mode. There, flick up or down for the next video, flick left or right to change the track, and pinch quickly to pause. For a presentation, a setting makes every flick turn a slide.
> Fist, held: mute.
> Open hand, kept up: Yeddin sleeps, so you can talk with your hands.
>
> WHO IT IS FOR
> Presenters and teachers, who turn slides from anywhere in the room. Anyone with wet, dirty or busy hands: a recipe while you knead, a manual while you repair. Musicians, who turn the page of a score. The sofa and the bed.
>
> PRIVATE
> The camera's picture is read in memory and thrown away. Nothing is recorded or uploaded, there is no account, and your voice never leaves your computer either. The app uses the internet for one thing: if you want to type by voice, it downloads the speech model once, after asking you.
>
> GOOD TO KNOW
> Rest your arm wherever you like: the cursor adapts to where your hand is.
> It works best with light on your hand and your whole hand in the picture.
> The cursor suits buttons and links better than pixel-precise drawing.
> It can't control apps that run as administrator.
> Free for everyone, at home and at work.
> In English, French and Arabic.

**What's new in this version** (1.9.2, for people who have 1.9.1)

> Voice typing is 20 times smaller: 33 MB for each language, and it needs far less memory. Download your languages again with the microphone key or in the settings.
> Arabic is understood much better.
> Lower your hand while you speak: Yeddin keeps writing.
> Flicks of the finger count more often, and a hand that comes back slowly no longer turns back.
> Downloads go on by themselves when the internet comes back.
> The status in the corner of the screen stays there.

**Product features**

- Move the cursor, click, right-click, drag and scroll with one hand
- Zoom with two
- Type on a keyboard that appears for text fields, in English, French and Arabic
- Or speak: it writes what you say, and your voice never leaves your computer
- Turn slides, change the track, and go to the next video with a flick
- Play, pause, volume and mute
- A short practice for the gestures
- Works with the webcam you already have
- Runs on your computer only: no account, no upload, no recording
- Ctrl+Alt+G switches it off and on from any app

**Search terms**: hand gestures, gesture control, webcam mouse, hand tracking, presentation remote, voice typing, air mouse

**Screenshots**, in this order, with their captions:

1. `1-point.png`: Point, and the cursor follows
2. `2-gestures.png`: Every gesture is one click away
3. `3-keyboard.png`: Click into a text field, and type with your hand
4. `4-voice.png`: Or pinch the microphone, and speak
5. `5-volume.png`: Thumb up for more volume
6. `6-settings.png`: Set it up for your hand and your room
7. `7-start.png`: Press Start, and open your hand to begin

**Store logos**: `poster-720x1080.png` as the 2:3 poster art, `square-1080x1080.png` as the 1:1 box art.

**Trailer**: leave it out. It shows a music player that looks like Spotify's, which a reviewer may take for the use of somebody else's brand.

- Copyright: © 2026 Mohamed Ali CHOUIKH
- Additional license terms: `https://github.com/DalyChouikh/yeddin/blob/main/LICENSE.md`
- Developed by: Mohamed Ali CHOUIKH

## Store listing, French

**Short description**

> Contrôlez votre ordinateur avec la main. Pointez pour déplacer le curseur, pincez pour cliquer, balayez pour changer de diapo ou de morceau. Il suffit d’une webcam, et rien ne quitte votre ordinateur.

**Description**

> Contrôlez votre ordinateur avec la main. Il suffit d’une webcam. Yeddin (يدين) veut dire « mains » en tunisien.
>
> Un soir d’hiver, j’ai voulu utiliser mon ordinateur sans sortir les mains de sous la couverture. En réalité virtuelle, on bouge la main et le curseur suit. Yeddin fait la même chose avec la webcam que vous avez déjà.
>
> CE QUE VOTRE MAIN PEUT FAIRE
> Pointer : le curseur suit.
> Pincer avec l’index : cliquer. Deux fois pour un double clic, maintenir pour faire glisser.
> Pincer avec le majeur : clic droit.
> Faire un V, vers le haut ou le bas : défiler.
> Pincer des deux mains et les écarter : zoom avant. Les rapprocher : zoom arrière.
> Cliquer dans un champ de texte : un clavier apparaît, en anglais, en français ou en arabe. Pincez ses touches pour écrire.
> Ou pincez son micro, baissez la main et parlez : Yeddin écrit, sans les « euh ».
> Pouce levé ou baissé : volume.
> Garder la main ouverte : passer en mode balayage. Balayez alors en haut ou en bas pour la vidéo suivante, à gauche ou à droite pour changer de morceau, et pincez vite pour mettre en pause. Pour une présentation, un réglage fait de chaque balayage un changement de diapo.
> Garder le poing fermé : couper le son.
> Garder la main ouverte plus longtemps : Yeddin se met en veille, et vous pouvez parler avec les mains.
>
> POUR QUI
> Pour présenter ou enseigner, et changer de diapo de n’importe où dans la salle. Pour les mains mouillées, sales ou occupées : une recette pendant que vous pétrissez, un manuel pendant que vous réparez. Pour les musiciens, qui tournent la page d’une partition. Pour le canapé et le lit.
>
> VIE PRIVÉE
> L’image de la caméra est lue en mémoire, puis jetée. Rien n’est enregistré ni envoyé, il n’y a pas de compte, et votre voix ne quitte jamais votre ordinateur non plus. L’app n’utilise Internet que pour une chose : si vous voulez dicter, elle télécharge une fois le modèle vocal, après vous l’avoir demandé.
>
> BON À SAVOIR
> Posez votre bras où vous voulez : le curseur s’adapte à la position de votre main.
> Yeddin marche le mieux quand votre main est éclairée et entière dans l’image.
> Le curseur convient mieux aux boutons et aux liens qu’au dessin au pixel près.
> Yeddin ne peut pas contrôler les apps lancées en tant qu’administrateur.
> Gratuit pour tout le monde, à la maison et au travail.
> En anglais, en français et en arabe.

**What's new in this version**

> La dictée est 20 fois plus légère : 33 Mo par langue, et beaucoup moins de mémoire. Téléchargez à nouveau vos langues avec la touche du micro ou dans les réglages.
> L’arabe est bien mieux compris.
> Baissez la main pendant que vous parlez : Yeddin continue d’écrire.
> Les balayages du doigt comptent plus souvent, et une main qui revient lentement ne fait plus revenir en arrière.
> Les téléchargements reprennent tout seuls quand Internet revient.
> L’état affiché dans le coin de l’écran y reste.

**Product features**

- Déplacer le curseur, cliquer, faire un clic droit, faire glisser et défiler d’une seule main
- Zoomer avec les deux
- Écrire avec un clavier qui apparaît pour les champs de texte, en anglais, en français et en arabe
- Ou dicter : Yeddin écrit ce que vous dites, et votre voix ne quitte jamais votre ordinateur
- Changer de diapo, de morceau ou de vidéo d’un geste
- Lecture, pause, volume et son coupé
- Un court entraînement pour apprendre les gestes
- Marche avec la webcam que vous avez déjà
- Tout se passe sur votre ordinateur : pas de compte, pas d’envoi, pas d’enregistrement
- Ctrl+Alt+G l’arrête et le relance depuis n’importe quelle app

**Search terms**: gestes de la main, contrôle par gestes, souris webcam, télécommande présentation, sans contact, clavier virtuel, dictée

**Captions of the screenshots**:

1. Pointez, et le curseur suit
2. Tous les gestes sont à un clic
3. Cliquez dans un champ de texte, et écrivez avec la main
4. Ou pincez le micro, et parlez
5. Pouce levé pour monter le son
6. Réglez-le pour votre main et votre pièce
7. Appuyez sur Démarrer, puis ouvrez la main

## Store listing, Arabic

**Short description**

> تحكّم في حاسوبك بيدك. أشِر لتحريك المؤشر، واقرص للنقر، وحرّك يدك بسرعة لتغيير الشريحة أو الأغنية. كل ما تحتاجه كاميرا ويب، ولا شيء يغادر حاسوبك.

**Description**

> تحكّم في حاسوبك بيدك. كل ما تحتاجه كاميرا ويب. Yeddin تعني «يدين» باللهجة التونسية.
>
> في إحدى الليالي الباردة أردت استخدام حاسوبي دون أن أُخرج يديّ من تحت الغطاء. في الواقع الافتراضي تحرّك يدك فيتبعها المؤشر، ويفعل Yeddin ذلك بكاميرا الويب التي لديك.
>
> ما الذي تستطيع يدك فعله
> أشِر بالسبّابة: يتبعك المؤشر.
> اقرص بالسبّابة والإبهام: نقر. مرتين للنقر المزدوج، واستمر في القرص للسحب.
> المس الوسطى بالإبهام: نقر بالزر الأيمن.
> علامة V للأعلى أو للأسفل: تمرير.
> اقرص بكلتا اليدين وأبعدهما: تكبير. قرّبهما: تصغير.
> انقر في حقل نص: تظهر لوحة مفاتيح بالإنجليزية أو الفرنسية أو العربية. اقرص مفاتيحها للكتابة.
> أو اقرص الميكروفون وأنزِل يدك وتكلّم: يكتب Yeddin ما تقوله.
> الإبهام للأعلى أو للأسفل: مستوى الصوت.
> أبقِ يدك مفتوحة: الانتقال إلى وضع التقليب. فيه، حرّك إصبعك بسرعة للأعلى أو للأسفل للفيديو التالي، ولليسار أو لليمين لتغيير المقطع، واقرص بسرعة للإيقاف المؤقت. وللعروض التقديمية إعداد يجعل كل حركة سريعة تقلب شريحة.
> أبقِ قبضتك مغلقة: كتم الصوت.
> أبقِ يدك مفتوحة أكثر: ينام Yeddin، فتتكلم بيديك بحرّية.
>
> لمن هذا التطبيق
> لمن يقدّم عرضًا أو درسًا ويقلب الشرائح من أي مكان في القاعة. لمن كانت يداه مبلّلتين أو متّسختين أو مشغولتين: وصفة وأنت تعجن، أو دليل وأنت تُصلح. للموسيقيين الذين يقلبون صفحة النوتة. وللأريكة والسرير.
>
> الخصوصية
> تُقرأ صورة الكاميرا في الذاكرة ثم تُحذف. لا شيء يُسجَّل أو يُرسَل، ولا حاجة إلى حساب، وصوتك أيضًا لا يغادر حاسوبك أبدًا. يستخدم التطبيق الإنترنت لأمر واحد: إذا أردت الكتابة بالصوت، ينزّل نموذج الصوت مرة واحدة بعد أن يسألك.
>
> من المفيد أن تعرف
> أرِح ذراعك حيث تشاء: يتكيّف المؤشر مع مكان يدك.
> يعمل بأفضل شكل حين يكون الضوء على يدك وتظهر يدك كاملة في الصورة.
> المؤشر مناسب للأزرار والروابط أكثر من الرسم الدقيق.
> لا يستطيع التحكم في التطبيقات التي تعمل بصلاحيات المسؤول.
> مجاني للجميع، في البيت وفي العمل.
> بالإنجليزية والفرنسية والعربية.

**What's new in this version**

> الكتابة بالصوت أخفّ بعشرين مرة: 33 ميغابايت لكل لغة، وذاكرة أقل بكثير. نزّل لغاتك من جديد بمفتاح الميكروفون أو من الإعدادات.
> فهمُ العربية أفضل بكثير.
> أنزِل يدك وأنت تتكلم: يواصل Yeddin الكتابة.
> حركات الإصبع السريعة تُحتسب أكثر، واليد التي ترجع ببطء لم تعد تعيدك إلى الوراء.
> تُستأنف التنزيلات وحدها حين يعود الإنترنت.
> تبقى الحالة ظاهرة في زاوية الشاشة.

**Product features**

- تحريك المؤشر والنقر والنقر بالزر الأيمن والسحب والتمرير بيد واحدة
- التكبير بكلتا اليدين
- الكتابة بلوحة مفاتيح تظهر عند حقول النص، بالإنجليزية والفرنسية والعربية
- أو تكلّم: يكتب Yeddin ما تقوله، وصوتك لا يغادر حاسوبك أبدًا
- تغيير الشريحة أو المقطع أو الفيديو بحركة واحدة
- تشغيل وإيقاف مؤقت ومستوى الصوت وكتمه
- تدريب قصير على الإيماءات
- يعمل بكاميرا الويب التي لديك
- كل شيء على حاسوبك: لا حساب ولا إرسال ولا تسجيل
- يوقفه Ctrl+Alt+G ويعيد تشغيله من أي تطبيق

**Search terms**: إيماءات اليد، التحكم بالإيماءات، ماوس بالكاميرا، تتبع اليد، عرض تقديمي، الكتابة بالصوت، لوحة مفاتيح

**Captions of the screenshots**:

1. أشِر، فيتبعك المؤشر
2. كل الإيماءات على بُعد نقرة
3. انقر في حقل نص، واكتب بيدك
4. أو اقرص الميكروفون وتكلّم
5. الإبهام للأعلى لرفع الصوت
6. اضبطه على يدك وغرفتك
7. اضغط على «ابدأ» وافتح يدك
